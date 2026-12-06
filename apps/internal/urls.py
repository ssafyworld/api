from django.urls import path

from apps.internal.views import UserPresenceView

urlpatterns = [
    path("users/<int:user_id>/presence/", UserPresenceView.as_view(), name="internal-user-presence"),
]
