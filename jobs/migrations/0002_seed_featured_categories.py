from django.db import migrations


FEATURED_CATEGORIES = [
    ('Software & IT', 'software-it', 'bi-code-slash', 1),
    ('Design & Creative', 'design-creative', 'bi-palette', 2),
    ('Marketing', 'marketing', 'bi-megaphone', 3),
    ('Finance', 'finance', 'bi-graph-up-arrow', 4),
    ('Sales', 'sales', 'bi-briefcase', 5),
    ('Human Resources', 'human-resources', 'bi-people', 6),
    ('Customer Support', 'customer-support', 'bi-headset', 7),
    ('Engineering', 'engineering', 'bi-gear-wide-connected', 8),
]


def seed_categories(apps, schema_editor):
    JobCategory = apps.get_model('jobs', 'JobCategory')
    for name, slug, icon_class, order in FEATURED_CATEGORIES:
        JobCategory.objects.update_or_create(
            slug=slug,
            defaults={
                'name': name,
                'icon_class': icon_class,
                'display_order': order,
                'is_featured': True,
            },
        )


def unseed_categories(apps, schema_editor):
    JobCategory = apps.get_model('jobs', 'JobCategory')
    slugs = [item[1] for item in FEATURED_CATEGORIES]
    JobCategory.objects.filter(slug__in=slugs).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('jobs', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_categories, reverse_code=unseed_categories),
    ]
