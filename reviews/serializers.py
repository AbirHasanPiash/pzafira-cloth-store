from rest_framework import serializers
from .models import Review

class ReviewSerializer(serializers.ModelSerializer):
    user = serializers.StringRelatedField(read_only=True)
    user_id = serializers.IntegerField(source='user.id', read_only=True)

    class Meta:
        model = Review
        fields = ['id', 'product', 'user', 'user_id', 'rating', 'comment', 'created_at', 'updated_at']
        # `product` comes from the nested route, never the body: leaving it
        # writable made it a required field that the view then overrode anyway.
        read_only_fields = ['product', 'user', 'user_id', 'created_at', 'updated_at']
