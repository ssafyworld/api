from django.urls import path

from apps.internal.views import UserPresenceView, UserStudyStopView

urlpatterns = [
    path("users/<int:user_id>/presence/", UserPresenceView.as_view(), name="internal-user-presence"),
    path("users/<int:user_id>/study/stop/", UserStudyStopView.as_view(), name="internal-user-study-stop"),
]
