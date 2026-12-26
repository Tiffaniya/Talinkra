from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from accounts.candidate_utils import delete_stored_file
from accounts.models import CandidateNotification
from communications.services import notify_admins
from .forms import CompanyLogoForm, CompanyProfileForm
from .models import Company, CompanyVerificationHistory
from .utils import employer_required, get_employer_dashboard_context, get_owned_company


@employer_required
def employer_company_detail_view(request):
    """View and edit the authenticated employer's own company profile."""
    company = get_owned_company(request.user)
    if company is None:
        messages.info(request, 'Please register your company profile to get started.')
        return redirect('employer_company:register')

    if request.method == 'POST':
        form = CompanyProfileForm(request.POST, instance=company)
        if form.is_valid():
            try:
                resubmitted = False
                with transaction.atomic():
                    updated_company = form.save(commit=False)
                    if updated_company.verification_status == Company.VerificationStatus.REQUIRES_CORRECTION:
                        previous = updated_company.verification_status
                        updated_company.verification_status = Company.VerificationStatus.PENDING
                        updated_company.is_verified = False
                        resubmitted = True
                    updated_company.save()
                    if resubmitted:
                        CompanyVerificationHistory.objects.create(
                            company=updated_company,
                            previous_status=previous,
                            new_status=Company.VerificationStatus.PENDING,
                            reviewed_by=request.user,
                            notes='Employer submitted updated company details for re-verification.',
                        )
                    profile = request.user.profile
                    profile.company = updated_company
                    profile.company_name = updated_company.name
                    profile.save(update_fields=['company', 'company_name'])
                if resubmitted:
                    notify_admins(
                        title=f'Verification Resubmitted: {updated_company.name}',
                        message=f'{updated_company.name} updated their profile for verification review.',
                        notification_type=CandidateNotification.NotificationType.EMPLOYER_VERIFICATION,
                        category=CandidateNotification.Category.VERIFICATION,
                        related_company=updated_company,
                        action_url=reverse('admin_dashboard:company_detail', args=[updated_company.pk]),
                    )
                messages.success(request, 'Company profile updated successfully.')
                return redirect('employer_company:detail')
            except IntegrityError:
                form.add_error('name', 'A company with this name is already registered on Talinkra.')
    else:
        form = CompanyProfileForm(instance=company)

    return render(
        request,
        'companies/employer_company_profile.html',
        get_employer_dashboard_context(
            request,
            'company',
            {
                'form': form,
            },
        ),
    )


@employer_required
def employer_company_register_view(request):
    """Register a new company owned exclusively by the authenticated employer."""
    existing_company = get_owned_company(request.user)
    if existing_company is not None:
        messages.info(request, f'You already manage {existing_company.name}.')
        return redirect('employer_company:detail')

    if request.method == 'POST':
        form = CompanyProfileForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    company = form.save(commit=False)
                    company.owner = request.user
                    company.save()

                    profile = request.user.profile
                    profile.company = company
                    profile.company_name = company.name
                    profile.save(update_fields=['company', 'company_name'])
                notify_admins(
                    title=f'New Company Pending Verification: {company.name}',
                    message=f'{company.name} registered and is awaiting employer verification.',
                    notification_type=CandidateNotification.NotificationType.EMPLOYER_VERIFICATION,
                    category=CandidateNotification.Category.VERIFICATION,
                    related_company=company,
                    action_url=reverse('admin_dashboard:company_detail', args=[company.pk]),
                )
                messages.success(request, f'{company.name} has been registered on Talinkra.')
                return redirect('employer_company:detail')
            except IntegrityError:
                form.add_error('name', 'A company with this name is already registered on Talinkra.')
    else:
        initial = {}
        profile = getattr(request.user, 'profile', None)
        if profile and profile.company_name:
            initial['name'] = profile.company_name
        form = CompanyProfileForm(initial=initial)

    return render(
        request,
        'companies/employer_company_register.html',
        get_employer_dashboard_context(
            request,
            'company',
            {
                'form': form,
            },
        ),
    )


@employer_required
def employer_company_logo_view(request):
    """Upload, replace, or remove the logo for the employer's own company."""
    company = get_owned_company(request.user)
    if company is None:
        messages.info(request, 'Register your company profile before uploading a logo.')
        return redirect('employer_company:register')

    if request.method == 'POST':
        action = request.POST.get('action', 'upload')
        if action == 'remove':
            if company.logo:
                delete_stored_file(company.logo)
                company.logo = None
                company.save(update_fields=['logo', 'updated_at'])
                messages.success(request, 'Company logo removed.')
            return redirect('employer_company:logo')

        old_name = company.logo.name if company.logo else None
        old_storage = company.logo.storage if company.logo else None
        form = CompanyLogoForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            updated_company = form.save()

            if (
                old_name
                and old_storage
                and old_name != updated_company.logo.name
                and old_storage.exists(old_name)
            ):
                old_storage.delete(old_name)

            messages.success(request, 'Company logo updated successfully.')
            return redirect('employer_company:logo')
    else:
        form = CompanyLogoForm(instance=company)

    return render(
        request,
        'companies/employer_company_logo.html',
        get_employer_dashboard_context(
            request,
            'logo',
            {
                'form': form,
            },
        ),
    )
