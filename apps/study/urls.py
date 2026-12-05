from django.urls import path

from apps.study.views import StudyStartView, StudyStatView, StudyStopView

urlpatterns = [
    path("", StudyStatView.as_view(), name="study-stat"),
    path("start/", StudyStartView.as_view(), name="study-start"),
    path("stop/", StudyStopView.as_view(), name="study-stop"),
]
