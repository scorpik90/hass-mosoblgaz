"""Binary sensors for Mosoblgaz contracts and devices."""

from abc import ABC
from typing import final

from homeassistant import config_entries
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import homeassistant.util.dt as dt_util

from custom_components.mosoblgaz import (
    ConfigEntryLoggerAdapter,
    MosoblgazCoordinatorEntity,
    MosoblgazUpdateCoordinator,
)
from custom_components.mosoblgaz.api import Meter
from custom_components.mosoblgaz.const import *


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: config_entries.ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up the binary sensor platform for a config entry."""
    logger = ConfigEntryLoggerAdapter(config_entry=config_entry)
    logger.debug("Setting up binary_sensor platform entry")

    coordinator: MosoblgazUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    new_entities = []
    for contract in coordinator.data.values():
        for meter in contract.meters.values():
            new_entities.append(
                MosoblgazMeterVerificationOverdueBinarySensor(coordinator, meter)
            )

    if new_entities:
        logger.info("Adding %d entities for binary_sensor platform", len(new_entities))
        async_add_entities(new_entities)
    else:
        logger.info("No new entities for binary_sensor platform")

    return True


class MosoblgazMeterBinarySensor(MosoblgazCoordinatorEntity, BinarySensorEntity, ABC):
    """Base class for binary sensors tied to a meter."""

    def __init__(self, coordinator: MosoblgazUpdateCoordinator, meter: Meter) -> None:
        self.meter = meter
        super().__init__(coordinator)

        self._attr_is_on = None
        self._attr_extra_state_attributes = {
            ATTR_CONTRACT_CODE: meter.contract.contract_id,
            ATTR_METER_CODE: meter.device_id,
            ATTR_SERIAL: meter.serial,
            ATTR_NEXT_CHECK_DATE: None,
        }
        # Device registry fields must be strings, while the API may return ints.
        model = str(meter.model) if meter.model is not None else None
        manufacturer = (
            str(meter.manufacturer) if meter.manufacturer is not None else None
        )
        serial_number = str(meter.serial) if meter.serial is not None else None

        self._attr_device_info = DeviceInfo(
            translation_key="device",
            translation_placeholders={ATTR_MODEL: model or ""},
            model=model,
            manufacturer=manufacturer,
            model_id=str(meter.device_class_code),
            serial_number=serial_number,
            identifiers={(DOMAIN, "device_{}".format(meter.device_id))},
            via_device=(DOMAIN, "contract_{}".format(meter.contract.contract_id)),
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        # Apply coordinator data immediately on startup.
        self._handle_coordinator_update()

    def _handle_meter_update(self) -> None:
        """Update the entity from current meter data."""

    def _handle_meter_missing(self) -> None:
        """Handle a meter that disappeared from coordinator data."""
        self._attr_is_on = None
        self._attr_extra_state_attributes[ATTR_NEXT_CHECK_DATE] = None

    @final
    def _handle_coordinator_update(self) -> None:
        """Handle coordinator data retrieval."""
        try:
            self.meter = self.coordinator.data[self.meter.contract.contract_id].meters[
                self.meter.device_id
            ]
        except (AttributeError, KeyError):
            self.logger.debug("Entity %s has no meter to update with", self.entity_id)
            self._attr_available = False
            self._handle_meter_missing()
        else:
            self.logger.debug("Entity %s updates with matching meter", self.entity_id)
            self._attr_available = True
            self._handle_meter_update()


class MosoblgazMeterVerificationOverdueBinarySensor(MosoblgazMeterBinarySensor):
    """Report whether meter verification is overdue."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "meter_verification_overdue"

    def __init__(self, coordinator: MosoblgazUpdateCoordinator, meter: Meter) -> None:
        super().__init__(coordinator, meter)
        self._attr_unique_id = "meter_verification_overdue_{}".format(meter.device_id)

    def _handle_meter_update(self) -> None:
        next_check = self.meter.date_next_check
        self._attr_extra_state_attributes[ATTR_NEXT_CHECK_DATE] = (
            next_check.isoformat() if next_check else None
        )
        self._attr_is_on = (
            next_check < dt_util.now().date() if next_check is not None else None
        )
