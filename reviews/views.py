from rest_framework import viewsets, permissions
from rest_framework.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from products.models import Product
from .models import Review
from .serializers import ReviewSerializer
from .permissions import IsOwnerOrAdmin


class ReviewViewSet(viewsets.ModelViewSet):
    """
    API endpoint for managing product reviews.

    - Allows authenticated users to:
      • Create a review for a specific product (one review per product).
      • Update or delete their own reviews.

    - Allows all users to:
      • View reviews for a specific product.

    - Restrictions:
      • A user can only leave one review per product.
      • Attempting to review the same product again will raise a validation error.
    """
    serializer_class = ReviewSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsOwnerOrAdmin]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Review.objects.none()
        return Review.objects.select_related('user').filter(
            product_id=self.kwargs['detail_product_pk']
        )

    def perform_create(self, serializer):
        if getattr(self, 'swagger_fake_view', False):
            return
        # Resolve the product instead of trusting the URL segment: an unknown id
        # used to reach the database as a foreign key violation, and a numeric
        # one was saved as the string it arrived as, so the created review came
        # back with "product": "1" where a read returns 1.
        product = get_object_or_404(Product, pk=self.kwargs['detail_product_pk'])
        user = self.request.user

        if Review.objects.filter(user=user, product=product).exists():
            raise ValidationError("You have already reviewed this product. You can update your review instead.")

        serializer.save(user=user, product=product)