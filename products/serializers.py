from rest_framework import serializers
from .models import Category, Brand, Product, ProductImage, Color, Size, ProductVariant
from reviews.serializers import ReviewSerializer

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name']


class BrandSerializer(serializers.ModelSerializer):
    logo = serializers.ImageField(required=False, allow_null=True)
    class Meta:
        model = Brand
        fields = ['id', 'name', 'logo']


class ColorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Color
        fields = ['id', 'name']


class SizeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Size
        fields = ['id', 'name']


class ProductImageSerializer(serializers.ModelSerializer):
    # extra_kwargs is ignored for explicitly declared fields, so the intended
    # `required: False` never applied and a PUT could not toggle is_primary
    # without re-uploading the file.
    image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = ProductImage
        fields = ['id', 'image', 'is_primary', 'uploaded_at']
        read_only_fields = ['uploaded_at']



class ProductSerializer(serializers.ModelSerializer):
    brand = serializers.CharField(source='brand.name', read_only=True)
    category = serializers.CharField(source='category.name', read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = [
            'id', 'name', 'target_audience', 'description', 'category', 'brand',
             'images', 'is_active', 'created_at'
        ]


class ProductVariantSerializer(serializers.ModelSerializer):
    # Dotted sources can only be read; declaring them writable advertised them
    # in the schema as accepted input that DRF would refuse to save.
    product = serializers.CharField(source='product.name', read_only=True)
    product_id = serializers.IntegerField(source='product.id', read_only=True)
    color = serializers.CharField(source='color.name', read_only=True)
    size = serializers.CharField(source='size.name', read_only=True)

    class Meta:
        model = ProductVariant
        fields = ['id', 'product', 'product_id', 'color', 'size', 'stock', 'price']


class DetailProductSerializer(serializers.ModelSerializer):
    brand = serializers.CharField(source='brand.name', read_only=True)
    category = serializers.CharField(source='category.name', read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    variants = ProductVariantSerializer(many=True, read_only=True)
    reviews = ReviewSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = [
            'id', 'name', 'target_audience', 'description', 'category', 'brand', 'images',
            'variants', 'reviews', 'average_rating', 'is_active', 'created_at'
        ]


class ProductCreateUpdateSerializer(serializers.ModelSerializer):
    brand = serializers.SlugRelatedField(
        slug_field='name',
        queryset=Brand.objects.all()
    )
    category = serializers.SlugRelatedField(
        slug_field='name',
        queryset=Category.objects.all()
    )

    class Meta:
        model = Product
        fields = [
            'id',
            'name',
            'target_audience',
            'description',
            'brand',
            'category',
            'is_active',
        ]


class ProductVariantCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = ['id', 'color', 'size', 'stock', 'price']

    def validate(self, attrs):
        # The product comes from the nested route rather than the body, so DRF
        # cannot build the ('product', 'color', 'size') uniqueness validator on
        # its own and a repeat combination surfaces as a 500 IntegrityError.
        view = self.context.get('view')
        product_id = getattr(view, 'kwargs', {}).get('detail_product_pk')
        color = attrs.get('color', getattr(self.instance, 'color', None))
        size = attrs.get('size', getattr(self.instance, 'size', None))

        if product_id is None or color is None or size is None:
            return attrs

        clashes = ProductVariant.objects.filter(
            product_id=product_id, color=color, size=size
        )
        if self.instance is not None:
            clashes = clashes.exclude(pk=self.instance.pk)
        if clashes.exists():
            raise serializers.ValidationError(
                'This product already has a variant with that color and size.'
            )
        return attrs
