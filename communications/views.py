from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.candidate_utils import candidate_required
from accounts.candidate_views import _dashboard_context as candidate_dashboard_context
from companies.utils import employer_required, get_employer_dashboard_context, get_owned_company
from jobs.models import JobApplication
from .forms import DirectMessageForm
from .models import Conversation, DirectMessage
from .services import get_or_create_conversation_for_application, send_direct_message


def _mark_conversation_read(conversation, viewer):
    DirectMessage.objects.filter(
        conversation=conversation,
        receiver=viewer,
        is_read=False,
    ).update(is_read=True, read_at=timezone.now())


@candidate_required
def candidate_messages_list_view(request):
    """List paginated private conversations for the logged-in candidate."""
    convs_qs = (
        Conversation.objects.filter(candidate=request.user)
        .select_related('job', 'job__company', 'employer', 'application')
        .annotate(
            unread_count=Count(
                'messages',
                filter=Q(messages__receiver=request.user, messages__is_read=False),
            ),
            total_messages=Count('messages'),
        )
        .order_by('-last_message_at', '-created_at')
    )
    paginator = Paginator(convs_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'communications/candidate_messages.html',
        candidate_dashboard_context(
            request,
            'messages',
            {
                'conversations': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
            },
        ),
    )


@candidate_required
def candidate_start_application_conversation_view(request, app_pk):
    """Open or create the authorized conversation for a candidate's own JobApplication."""
    application = get_object_or_404(
        JobApplication.objects.select_related('job', 'job__company', 'job__company__owner'),
        pk=app_pk,
        applicant=request.user,
    )
    try:
        conversation = get_or_create_conversation_for_application(application)
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else 'Cannot start conversation.')
        return redirect('candidate:application_detail', pk=application.pk)
    return redirect('candidate:message_detail', pk=conversation.pk)


@candidate_required
def candidate_message_detail_view(request, pk):
    """View and reply in a private candidate-employer conversation (strict participant check)."""
    conversation = get_object_or_404(
        Conversation.objects.select_related(
            'application',
            'job',
            'job__company',
            'job__company__owner',
            'candidate',
            'employer',
        ),
        pk=pk,
    )
    if not conversation.is_participant(request.user) or conversation.candidate_id != request.user.pk:
        raise PermissionDenied('You do not have permission to view this conversation.')

    _mark_conversation_read(conversation, request.user)

    if request.method == 'POST':
        form = DirectMessageForm(request.POST)
        if form.is_valid():
            try:
                send_direct_message(
                    conversation=conversation,
                    sender=request.user,
                    body=form.cleaned_data['body'],
                )
            except ValidationError as exc:
                form.add_error('body', exc.messages[0] if exc.messages else 'Could not send message.')
            else:
                messages.success(request, 'Message sent.')
                return redirect('candidate:message_detail', pk=conversation.pk)
    else:
        form = DirectMessageForm()

    msgs_qs = conversation.messages.select_related('sender', 'receiver').order_by('-created_at', '-id')
    paginator = Paginator(msgs_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    thread_messages = list(reversed(page_obj.object_list))

    return render(
        request,
        'communications/candidate_conversation_detail.html',
        candidate_dashboard_context(
            request,
            'messages',
            {
                'conversation': conversation,
                'thread_messages': thread_messages,
                'page_obj': page_obj,
                'form': form,
            },
        ),
    )


@employer_required
def employer_messages_list_view(request):
    """List paginated private conversations strictly scoped to the employer's owned company."""
    company = get_owned_company(request.user)
    if company is None:
        convs_qs = Conversation.objects.none()
    else:
        convs_qs = (
            Conversation.objects.filter(employer=request.user, job__company=company)
            .select_related('job', 'job__company', 'candidate', 'application')
            .annotate(
                unread_count=Count(
                    'messages',
                    filter=Q(messages__receiver=request.user, messages__is_read=False),
                ),
                total_messages=Count('messages'),
            )
            .order_by('-last_message_at', '-created_at')
        )

    paginator = Paginator(convs_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'communications/employer_messages.html',
        get_employer_dashboard_context(
            request,
            'messages',
            {
                'conversations': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
            },
        ),
    )


@employer_required
def employer_start_application_conversation_view(request, app_pk):
    """Open or create the authorized conversation for an application belonging to the employer's company."""
    company = get_owned_company(request.user)
    if company is None:
        messages.info(request, 'Please register your company profile first.')
        return redirect('employer_company:register')

    application = get_object_or_404(
        JobApplication.objects.select_related('job', 'job__company', 'job__company__owner', 'applicant'),
        pk=app_pk,
        job__company=company,
    )
    try:
        conversation = get_or_create_conversation_for_application(application)
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else 'Cannot start conversation.')
        return redirect('employer:application_detail', pk=application.pk)
    return redirect('employer:message_detail', pk=conversation.pk)


@employer_required
def employer_message_detail_view(request, pk):
    """View and reply in a private employer-candidate conversation (strict participant & ownership check)."""
    company = get_owned_company(request.user)
    conversation = get_object_or_404(
        Conversation.objects.select_related(
            'application',
            'job',
            'job__company',
            'job__company__owner',
            'candidate',
            'employer',
        ),
        pk=pk,
    )
    if (
        company is None
        or conversation.job.company_id != company.pk
        or not conversation.is_participant(request.user)
        or conversation.employer_id != request.user.pk
    ):
        raise PermissionDenied('You do not have permission to view this conversation.')

    _mark_conversation_read(conversation, request.user)

    if request.method == 'POST':
        form = DirectMessageForm(request.POST)
        if form.is_valid():
            try:
                send_direct_message(
                    conversation=conversation,
                    sender=request.user,
                    body=form.cleaned_data['body'],
                )
            except ValidationError as exc:
                form.add_error('body', exc.messages[0] if exc.messages else 'Could not send message.')
            else:
                messages.success(request, 'Message sent to candidate.')
                return redirect('employer:message_detail', pk=conversation.pk)
    else:
        form = DirectMessageForm()

    msgs_qs = conversation.messages.select_related('sender', 'receiver').order_by('-created_at', '-id')
    paginator = Paginator(msgs_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    thread_messages = list(reversed(page_obj.object_list))

    return render(
        request,
        'communications/employer_conversation_detail.html',
        get_employer_dashboard_context(
            request,
            'messages',
            {
                'conversation': conversation,
                'thread_messages': thread_messages,
                'page_obj': page_obj,
                'form': form,
            },
        ),
    )
