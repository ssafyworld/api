from rest_framework import serializers

from apps.study.models import StudyStat


class StudyStatSerializer(serializers.ModelSerializer):
    studying = serializers.BooleanField(read_only=True)

    class Meta:
        model = StudyStat
        fields = ("total_ms", "balance_ms", "debt_ms", "studying")
        read_only_fields = fields
