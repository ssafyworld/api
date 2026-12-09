from django.db import IntegrityError, transaction
from django.db.models import F
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.realtime import survival_block
from apps.shop.catalog import all_items, get_item
from apps.shop.models import OwnedItem
from apps.shop.serializers import PurchaseSerializer
from apps.study.models import StudyStat

NOT_ENOUGH = {"non_field_errors": ["공부 시간이 부족합니다."]}
ALREADY_OWNED = {"non_field_errors": ["이미 보유한 아이템입니다."]}


def balance_of(user):
    return StudyStat.objects.values_list("balance_ms", flat=True).get(user=user)


class ShopItemsView(APIView):
    def get(self, request):
        equipped = dict(OwnedItem.objects.filter(user=request.user).values_list("item_id", "equipped"))
        items = [
            {
                "id": item.id,
                "category": item.category,
                "name": item.name,
                "price_ms": item.price_ms,
                "owned": item.id in equipped,
                "equipped": equipped.get(item.id, False),
            }
            for item in all_items()
        ]
        return Response({"items": items, "balance_ms": balance_of(request.user)})


class PurchaseView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "shop"

    def post(self, request):
        serializer = PurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_item(serializer.validated_data["item_id"])
        blocked = survival_block(request.user.id)
        if blocked:
            return blocked
        try:
            with transaction.atomic():
                updated = StudyStat.objects.filter(user=request.user, balance_ms__gte=item.price_ms).update(
                    balance_ms=F("balance_ms") - item.price_ms
                )
                if updated == 0:
                    return Response(NOT_ENOUGH, status=status.HTTP_409_CONFLICT)
                OwnedItem.objects.create(user=request.user, item_id=item.id, category=item.category)
        except IntegrityError:
            return Response(ALREADY_OWNED, status=status.HTTP_409_CONFLICT)
        return Response(
            {"item_id": item.id, "balance_ms": balance_of(request.user)},
            status=status.HTTP_201_CREATED,
        )
