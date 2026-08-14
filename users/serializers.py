from djoser.serializers import UserCreateSerializer, UserSerializer
from .models import User
from rest_framework import serializers


class CustomUserCreateSerializer(UserCreateSerializer):
    class Meta(UserCreateSerializer.Meta):
        model = User
        fields = ('id', 'email', 'first_name', 'last_name', 'phone', 'password')


class CustomUserSerializer(UserSerializer):
    class Meta(UserSerializer.Meta):
        model = User
        fields = ('id', 'email', 'first_name', 'last_name', 'phone', 'profile_picture', 'is_staff')


class UserProfileSerializer(serializers.ModelSerializer):
    # Optional, otherwise a PUT that only edits the name is rejected for not
    # re-uploading an avatar.
    profile_picture = serializers.ImageField(required=False, allow_null=True)
    class Meta:
        model = User
        fields = ['email', 'first_name', 'last_name', 'phone', 'profile_picture']
        read_only_fields = ['email']



class AdminUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id',
            'email',
            'first_name',
            'last_name',
            'phone',
            'profile_picture',
            'is_active',
            'is_staff',
            'is_superuser',
            'date_joined',
        ]
        read_only_fields = ['id', 'date_joined']