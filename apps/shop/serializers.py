from rest_framework import serializers

from apps.shop.catalog import get_item


class PurchaseSerializer(serializers.Serializer):
    item_id = serializers.CharField()

    def validate_item_id(self, value):
        item = get_item(value)
        if item is None or item.default:
            raise serializers.ValidationError("없는 아이템입니다.")
        return value
