import django_filters
from .models import Product

class ProductFilter(django_filters.FilterSet):
    min_price = django_filters.NumberFilter(field_name='variants__price', lookup_expr='gte')
    max_price = django_filters.NumberFilter(field_name='variants__price', lookup_expr='lte')

    class Meta:
        model = Product
        fields = ['category', 'brand', 'target_audience', 'variants__size', 'variants__color']

    def filter_queryset(self, queryset):
        # Every variant filter joins products_productvariant, so a product with
        # several matching variants comes back once per variant and inflates the
        # paginated count.
        return super().filter_queryset(queryset).distinct()