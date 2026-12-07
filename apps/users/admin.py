from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm

from apps.users.models import User


class UserCreationForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = User

    def clean_username(self):
        return self.cleaned_data.get("username")


class UserEditForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserEditForm
    add_form = UserCreationForm
    list_display = ("username", "nickname", "real_name", "student_id", "campus", "class_number", "is_active", "is_staff")
    list_filter = ("campus", "is_active", "is_staff", "is_superuser")
    search_fields = ("username", "nickname", "real_name", "student_id", "mattermost_username")
    ordering = ("id",)
    readonly_fields = ("date_joined", "last_login")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("프로필", {"fields": ("nickname", "real_name", "student_id", "campus", "class_number", "mattermost_username")}),
        ("권한", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("기록", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("username", "usable_password", "password1", "password2")}),
        ("프로필", {"classes": ("wide",), "fields": ("nickname", "real_name", "student_id", "campus", "class_number", "mattermost_username")}),
    )
