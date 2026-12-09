from rest_framework import serializers


class StealSerializer(serializers.Serializer):
    thief_id = serializers.IntegerField()
    victim_id = serializers.IntegerField()

    def validate(self, attrs):
        if attrs["thief_id"] == attrs["victim_id"]:
            raise serializers.ValidationError("자기 자신의 시간은 뺏을 수 없습니다.")
        return attrs
