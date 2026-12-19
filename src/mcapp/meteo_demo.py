"""Manual demo for `WeatherService` (`python -m mcapp.meteo_demo`); moved out of
`meteo.py` to keep it under its size pin."""

from __future__ import annotations

import sys

from .logging_setup import get_logger
from .meteo import WeatherService

logger = get_logger(__name__)


def main() -> None:
    """Produktions-Version"""
    # Freising
    stat_name = "Freising"
    lat = 48.4031
    lon = 11.7497

    # Alternative Station: Leonding, OÖ — 48.279331 N, 14.248746 E

    print("🚀 Ham Radio Wetter-Service - HYBRID VERSION")
    print("🔗 DWD BrightSky primär + OpenMeteo Ergänzung")
    print(f"📍 Standort: {lat}/{lon}")
    print("-" * 70)

    weather_service = WeatherService(lat, lon, stat_name, max_age_minutes=30)

    try:
        weather_data = weather_service.get_weather_data()
        print(weather_service.get_verbose_report(weather_data))

        if "error" not in weather_data:
            lora_packet = weather_service.format_for_lora(weather_data)
            print("\n📦 LoRa Ham Radio Nachricht:")
            print(f"   {lora_packet}")
            print(f"📏 Länge: {len(lora_packet)} Zeichen")

    except KeyboardInterrupt:
        print("\n🛑 Test durch Benutzer abgebrochen")
    except Exception:
        logger.exception("Unerwarteter Fehler")
        sys.exit(1)


if __name__ == "__main__":
    from .logging_setup import setup_logging

    setup_logging()
    main()
