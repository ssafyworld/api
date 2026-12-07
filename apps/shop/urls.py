from django.urls import path

from apps.shop.views import PurchaseView, ShopItemsView

urlpatterns = [
    path("items/", ShopItemsView.as_view(), name="shop-items"),
    path("purchase/", PurchaseView.as_view(), name="shop-purchase"),
]
