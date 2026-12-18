from rest_framework import serializers

from apps.llm.models import LLMProvider
from services.llm.entra import validate_entra_config


class LLMProviderSerializer(serializers.ModelSerializer):
    api_key = serializers.CharField(write_only=True, required=False, allow_blank=True)
    client_secret = serializers.CharField(write_only=True, required=False, allow_blank=True)

    def validate(self, data):
        if data.get("is_default"):
            org = data.get("organization")
            if (
                LLMProvider.objects.filter(organization=org, is_default=True)
                .exclude(id=getattr(self.instance, "id", None))
                .exists()
            ):
                raise serializers.ValidationError(
                    {"is_default": "Organization already has a default provider."}
                )

        auth_type = data.get("auth_type", getattr(self.instance, "auth_type", None))
        if auth_type == LLMProvider.AuthType.ENTRA_CLIENT_SECRET:
            auth_config = data.get("auth_config", getattr(self.instance, "auth_config", None) or {})
            try:
                validate_entra_config(auth_config)
            except ValueError as exc:
                raise serializers.ValidationError({"auth_config": str(exc)})

            # A client secret is required when creating a new Entra provider, or
            # when an explicit secret is supplied on update. Existing providers
            # without a new secret keep their stored value.
            if self.instance is None or "client_secret" in self.initial_data:
                if not data.get("client_secret"):
                    raise serializers.ValidationError(
                        {"client_secret": "A client secret is required for Entra auth."}
                    )
        return data

    def create(self, validated_data):
        api_key = validated_data.pop("api_key", "")
        client_secret = validated_data.pop("client_secret", "")
        instance = super().create(validated_data)
        if api_key:
            instance.api_key = api_key
        if client_secret:
            instance.client_secret = client_secret
        if api_key or client_secret:
            update_fields = []
            if api_key:
                update_fields.append("_api_key_encrypted")
            if client_secret:
                update_fields.append("_client_secret_encrypted")
            instance.save(update_fields=update_fields)
        return instance

    def update(self, instance, validated_data):
        api_key = validated_data.pop("api_key", None)
        client_secret = validated_data.pop("client_secret", None)
        instance = super().update(instance, validated_data)
        update_fields = []
        if api_key is not None:
            instance.api_key = api_key
            update_fields.append("_api_key_encrypted")
        if client_secret is not None:
            instance.client_secret = client_secret
            update_fields.append("_client_secret_encrypted")
        if update_fields:
            instance.save(update_fields=update_fields)
        return instance

    class Meta:
        model = LLMProvider
        fields = [
            "id",
            "organization",
            "name",
            "provider_type",
            "base_url",
            "api_key",
            "auth_type",
            "auth_config",
            "client_secret",
            "model",
            "is_default",
            "enabled",
            "config",
            "cost_per_1m_input_tokens",
            "cost_per_1m_output_tokens",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
