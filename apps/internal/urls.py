from django.urls import path

from apps.internal.views import SurvivalForfeitView, SurvivalStealView, UserPresenceView, UserStudyStopView

urlpatterns = [
    path("users/<int:user_id>/presence/", UserPresenceView.as_view(), name="internal-user-presence"),
    path("users/<int:user_id>/study/stop/", UserStudyStopView.as_view(), name="internal-user-study-stop"),
    path("users/<int:user_id>/survival/forfeit/", SurvivalForfeitView.as_view(), name="internal-survival-forfeit"),
    path("survival/steal/", SurvivalStealView.as_view(), name="internal-survival-steal"),
]
