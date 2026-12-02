from rest_framework.response import Response
from rest_framework import status, permissions, viewsets
from rest_framework.exceptions import PermissionDenied
from .models import Order
from .serializers import OrderSerializer
from .permissions import IsAdminOrReadOnlyOrder
from common.paginations import CustomPagination

class OrderViewSet(viewsets.ModelViewSet):
    """
    API endpoint for managing customer orders.

    - Allows authenticated users to:
      • View their own orders.

    - Allows admin users to:
      • View all orders.
      • Update or delete any order.

    - Restrictions:
      • Orders cannot be created here. They are created only when SSLCommerz
        confirms a payment (see payments.views and orders.services).
      • Only admin users can modify or delete orders after checkout.
    """

    permission_classes = [permissions.IsAuthenticated, IsAdminOrReadOnlyOrder]
    serializer_class = OrderSerializer
    pagination_class = CustomPagination

    def get_queryset(self):
        queryset = Order.objects.select_related('user').prefetch_related(
            'items__variant__product',
            'items__variant__color',
            'items__variant__size'
        )
        if getattr(self, 'swagger_fake_view', False):
            return queryset.none()
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)


    def create(self, request, *args, **kwargs):
        return Response(
            {'detail': 'Orders are created by paying through /payment/api/initiate/.'},
            status=status.HTTP_405_METHOD_NOT_ALLOWED
        )

    def update(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("You are not allowed to update an order after checkout.")
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("You are not allowed to update an order after checkout.")
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("Only admins can delete orders.")
        return super().destroy(request, *args, **kwargs)
