from rest_framework import serializers

from apps.shop.catalog import get_item


class PurchaseSerializer(serializers.Serializer):
    item_id = serializers.CharField()

    def validate_item_id(self, value):
        if get_item(value) is None:
            raise serializers.ValidationError("없는 아이템입니다.")
        return value
