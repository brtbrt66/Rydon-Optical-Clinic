from django.db import migrations

def forward(apps, schema_editor):
    Category=apps.get_model('clinic','ProductCategory')
    Product=apps.get_model('clinic','Product')
    for index,(kind,name) in enumerate([('frame','Frames'),('contact_lens','Contact Lenses'),('prescription_lens','Prescription Lenses'),('accessory','Accessories')]):
        category,_=Category.objects.get_or_create(name=name,defaults={'display_order':index})
        Product.objects.filter(category=kind,catalog_category__isnull=True).update(catalog_category=category)

class Migration(migrations.Migration):
    dependencies=[('clinic','0006_product_published_alter_product_image_and_more')]
    operations=[migrations.RunPython(forward,migrations.RunPython.noop)]
