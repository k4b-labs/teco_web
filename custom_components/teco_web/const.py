"""Konstanty integrace Teco WEB."""
from __future__ import annotations

DOMAIN = "teco_web"
MANUFACTURER = "Teco a.s. (Tecomat)"

CONF_PREFIX = "prefix"
CONF_DEVICE_NAME = "device_name"
CONF_ALLOW_CONTROL = "allow_control"
CONF_ALL_VARIABLES = "all_variables"
CONF_LOGIN = "login"
CONF_START_PAGE = "start_page"
CONF_APPLIED_PREFIX = "applied_prefix"   # předpona, se kterou integrace naposledy pojmenovala entity

DEFAULT_PREFIX = "teco_"
DEFAULT_NAME = "Tepelné čerpadlo"
DEFAULT_SCAN_INTERVAL = 60            # s
REQUEST_GAP = 0.3                     # s mezi požadavky na PLC
CRAWL_GAP = 0.5                       # s mezi stránkami při prohledávání
CRAWL_GAP_BG = 1.0                    # s mezi stránkami při prohledávání na pozadí (šetrně k PLC)
MAX_PAGES = 100
RECRAWL_INTERVAL_H = 24

# Ovládání (převzato z ověřeného toku Node-RED v6)
STEP_WAIT = 2.0          # s mezi stiskem šipky a čtením hodnoty
SWITCH_WAIT = 1.0        # s mezi zápisem přepínače a ověřením
SEQ_WAIT = 1.0           # s mezi kroky posloupnosti
MAX_PRESSES = 60         # nejvýše tolik stisků šipky na jeden příkaz

PLATFORMS = ["sensor", "binary_sensor", "switch", "number", "select", "button"]
STORAGE_VERSION = 1
