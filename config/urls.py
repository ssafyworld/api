from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.core.urls")),
    path("api/auth/", include("apps.users.urls")),
    path("api/study/", include("apps.study.urls")),
    path("api/shop/", include("apps.shop.urls")),
    path("api/internal/", include("apps.internal.urls")),
]
