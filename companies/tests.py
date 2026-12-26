import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import UserProfile
from .models import Company

User = get_user_model()


def _make_image_bytes(image_format='PNG'):
    buf = io.BytesIO()
    Image.new('RGB', (60, 60), color=(20, 43, 69)).save(buf, format=image_format)
    return buf.getvalue()


class CompanyOwnershipAndManagementTests(TestCase):
    """Verify company ownership, duplicate prevention, profile editing, logo validation, and permissions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.temp_media_dir = tempfile.mkdtemp(prefix='talinkra_company_media_')
        cls.media_override = override_settings(MEDIA_ROOT=cls.temp_media_dir)
        cls.media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls.media_override.disable()
        shutil.rmtree(cls.temp_media_dir, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.employer_a = User.objects.create_user(
            username='emp_a',
            email='emp_a@northstar.io',
            password='EmployerPass2026!',
            first_name='Alice',
            last_name='Owner',
        )
        self.company_a = Company.objects.create(
            owner=self.employer_a,
            name='Northstar Labs',
            industry='Software Engineering',
            location='Austin, TX',
        )
        UserProfile.objects.create(
            user=self.employer_a,
            role=UserProfile.Role.EMPLOYER,
            company=self.company_a,
            company_name=self.company_a.name,
        )

        self.employer_b = User.objects.create_user(
            username='emp_b',
            email='emp_b@newco.io',
            password='EmployerPass2026!',
            first_name='Bob',
            last_name='Builder',
        )
        UserProfile.objects.create(
            user=self.employer_b,
            role=UserProfile.Role.EMPLOYER,
        )

        self.candidate = User.objects.create_user(
            username='cand_user',
            email='cand@example.com',
            password='CandidatePass2026!',
        )
        UserProfile.objects.create(user=self.candidate, role=UserProfile.Role.CANDIDATE)

    def test_employer_signup_prevents_duplicate_company_claiming_and_fake_defaults(self):
        # Registering a new company via signup establishes ownership without fake industry/location
        signup_url = f"{reverse('accounts:register')}?role=employer"
        resp_new = self.client.post(
            signup_url,
            {
                'account_type': 'employer',
                'contact_name': 'Clara Lin',
                'email': 'clara@brightwave.io',
                'company_name': 'BrightWave Tech',
                'phone_number': '+1 555 321 9876',
                'password1': 'EmployerSecure2026!',
                'password2': 'EmployerSecure2026!',
                'accept_terms': 'on',
            },
        )
        self.assertRedirects(resp_new, reverse('employer:dashboard'))
        brightwave = Company.objects.get(name='BrightWave Tech')
        self.assertEqual(brightwave.owner.email, 'clara@brightwave.io')
        self.assertEqual(brightwave.industry, '')
        self.assertEqual(brightwave.location, '')

        self.client.post(reverse('accounts:logout'))

        # Attempting to sign up with an existing company name (case-insensitive) is rejected
        resp_dup = self.client.post(
            signup_url,
            {
                'account_type': 'employer',
                'contact_name': 'Impostor User',
                'email': 'impostor@example.com',
                'company_name': 'northstar labs',
                'password1': 'EmployerSecure2026!',
                'password2': 'EmployerSecure2026!',
                'accept_terms': 'on',
            },
        )
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'already registered on Talinkra')
        self.assertFalse(User.objects.filter(email='impostor@example.com').exists())
        self.company_a.refresh_from_db()
        self.assertEqual(self.company_a.owner, self.employer_a)

    def test_company_routes_enforce_authentication_and_employer_role(self):
        company_urls = [
            reverse('employer_company:detail'),
            reverse('employer_company:register'),
            reverse('employer_company:logo'),
        ]
        login_url = reverse('accounts:login')

        # Anonymous users redirected to login
        for url in company_urls:
            with self.subTest(user='anon', url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 302)
                self.assertIn(login_url, resp['Location'])

        # Candidate users denied (403)
        self.client.force_login(self.candidate)
        for url in company_urls:
            with self.subTest(user='candidate', url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

        # Staff user without employer role denied (403)
        staff_user = User.objects.create_user(
            username='staff_u',
            email='staff@talinkra.com',
            password='StaffPass2026!',
            is_staff=True,
        )
        self.client.force_login(staff_user)
        for url in company_urls:
            with self.subTest(user='staff', url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_employer_cannot_claim_or_edit_another_employers_company(self):
        # Even if UserProfile.company points to another employer's company, ownership blocks access
        self.employer_b.profile.company = self.company_a
        self.employer_b.profile.save(update_fields=['company'])

        self.client.force_login(self.employer_b)
        resp = self.client.get(reverse('employer_company:detail'))
        self.assertRedirects(resp, reverse('employer_company:register'))

        # Posting duplicate name on company registration is rejected
        dup_reg = self.client.post(
            reverse('employer_company:register'),
            {
                'name': 'NORTHSTAR LABS',
                'industry': 'FinTech',
                'location': 'Boston, MA',
            },
        )
        self.assertEqual(dup_reg.status_code, 200)
        self.assertContains(dup_reg, 'already registered on Talinkra')
        self.assertEqual(Company.objects.filter(name__iexact='Northstar Labs').count(), 1)
        self.company_a.refresh_from_db()
        self.assertEqual(self.company_a.owner, self.employer_a)

    def test_company_registration_and_profile_editing(self):
        self.client.force_login(self.employer_b)

        # Register new company for employer_b
        reg_resp = self.client.post(
            reverse('employer_company:register'),
            {
                'name': 'Vertex Systems',
                'industry': 'Cloud Infrastructure',
                'location': 'Seattle, WA',
                'website': 'https://vertexsystems.example.com',
                'company_size': Company.CompanySize.SMALL,
                'founded_year': 2020,
                'contact_email': 'talent@vertexsystems.example.com',
                'description': 'Reliable cloud platforms.',
            },
        )
        self.assertRedirects(reg_resp, reverse('employer_company:detail'))
        company_b = Company.objects.get(owner=self.employer_b)
        self.assertEqual(company_b.name, 'Vertex Systems')
        self.assertEqual(company_b.company_size, Company.CompanySize.SMALL)
        self.assertEqual(company_b.founded_year, 2020)

        # Cannot register a second company once one is owned
        second_reg = self.client.get(reverse('employer_company:register'))
        self.assertRedirects(second_reg, reverse('employer_company:detail'))

        # Edit own company profile
        edit_resp = self.client.post(
            reverse('employer_company:detail'),
            {
                'name': 'Vertex Cloud Systems',
                'industry': 'Distributed Systems',
                'location': 'Seattle, WA (Hybrid)',
                'website': 'https://vertexcloud.example.com',
                'company_size': Company.CompanySize.MEDIUM,
                'founded_year': 2020,
                'contact_email': 'careers@vertexcloud.example.com',
                'description': 'Updated organization profile.',
            },
        )
        self.assertRedirects(edit_resp, reverse('employer_company:detail'))
        company_b.refresh_from_db()
        self.assertEqual(company_b.name, 'Vertex Cloud Systems')
        self.assertEqual(company_b.industry, 'Distributed Systems')
        self.assertEqual(company_b.company_size, Company.CompanySize.MEDIUM)

        # Public company detail reflects updated data
        public_resp = self.client.get(company_b.get_absolute_url())
        self.assertEqual(public_resp.status_code, 200)
        self.assertContains(public_resp, 'Vertex Cloud Systems')

    def test_company_logo_upload_validation_and_removal(self):
        self.client.force_login(self.employer_a)
        logo_url = reverse('employer_company:logo')

        # Reject invalid extension / non-image file
        bad_file = SimpleUploadedFile('malware.txt', b'not an image', content_type='text/plain')
        r1 = self.client.post(logo_url, {'action': 'upload', 'logo': bad_file})
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, 'Company logo must be a JPG, PNG, or WebP image.')

        # Reject unsupported valid image format (GIF)
        gif_file = SimpleUploadedFile('anim.gif', _make_image_bytes('GIF'), content_type='image/gif')
        r_gif = self.client.post(logo_url, {'action': 'upload', 'logo': gif_file})
        self.assertEqual(r_gif.status_code, 200)
        self.assertContains(r_gif, 'Company logo must be a JPG, PNG, or WebP image.')

        # Reject spoofed PNG header
        fake_png = SimpleUploadedFile('fake.png', b'<html>bad</html>', content_type='image/png')
        r2 = self.client.post(logo_url, {'action': 'upload', 'logo': fake_png})
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, 'Could not process this company logo')

        # Reject oversized file (> 5 MB)
        oversized_png = SimpleUploadedFile(
            'oversized.png',
            b'0' * (5 * 1024 * 1024 + 10),
            content_type='image/png',
        )
        r_big = self.client.post(logo_url, {'action': 'upload', 'logo': oversized_png})
        self.assertEqual(r_big.status_code, 200)
        self.assertContains(r_big, 'Company logo size must be 5 MB or smaller.')

        # Accept valid PNG logo
        good_png = SimpleUploadedFile('northstar_logo.png', _make_image_bytes('PNG'), content_type='image/png')
        r3 = self.client.post(logo_url, {'action': 'upload', 'logo': good_png})
        self.assertRedirects(r3, logo_url)
        self.company_a.refresh_from_db()
        self.assertTrue(bool(self.company_a.logo))
        self.assertNotIn('northstar_logo', self.company_a.logo.name)
        saved_png_name = self.company_a.logo.name

        # Submitting empty upload form preserves existing logo
        r_empty = self.client.post(logo_url, {'action': 'upload'})
        self.assertEqual(r_empty.status_code, 200)
        self.assertContains(r_empty, 'Please choose a logo image to upload.')
        self.company_a.refresh_from_db()
        self.assertEqual(self.company_a.logo.name, saved_png_name)

        # Invalid replacement preserves existing uploaded file
        r_bad_replace = self.client.post(logo_url, {'action': 'upload', 'logo': fake_png})
        self.assertEqual(r_bad_replace.status_code, 200)
        self.company_a.refresh_from_db()
        self.assertEqual(self.company_a.logo.name, saved_png_name)
        self.assertTrue(self.company_a.logo.storage.exists(saved_png_name))

        # Replace with valid JPG and WebP logos
        for filename, fmt, ctype in (
            ('logo.jpg', 'JPEG', 'image/jpeg'),
            ('logo.webp', 'WEBP', 'image/webp'),
        ):
            with self.subTest(format=fmt):
                valid_img = SimpleUploadedFile(filename, _make_image_bytes(fmt), content_type=ctype)
                resp = self.client.post(logo_url, {'action': 'upload', 'logo': valid_img})
                self.assertRedirects(resp, logo_url)
                self.company_a.refresh_from_db()
                self.assertTrue(bool(self.company_a.logo))

        # Another employer cannot modify company_a's logo even if profile.company is mismatched
        current_logo_name = self.company_a.logo.name
        self.employer_b.profile.company = self.company_a
        self.employer_b.profile.save(update_fields=['company'])
        self.client.force_login(self.employer_b)
        b_post = self.client.post(logo_url, {'action': 'remove'})
        self.assertRedirects(b_post, reverse('employer_company:register'))
        self.company_a.refresh_from_db()
        self.assertEqual(self.company_a.logo.name, current_logo_name)

        # Remove logo cleanly as owner
        self.client.force_login(self.employer_a)
        r4 = self.client.post(logo_url, {'action': 'remove'})
        self.assertRedirects(r4, logo_url)
        self.company_a.refresh_from_db()
        self.assertFalse(bool(self.company_a.logo))

    def test_legacy_employer_dashboard_route_remains_functional(self):
        self.client.force_login(self.employer_a)
        resp = self.client.get(reverse('accounts:employer_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Northstar Labs')
        self.assertContains(resp, reverse('employer_company:detail'))
