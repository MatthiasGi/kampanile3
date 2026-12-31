from directorium import Directorium

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = "django-insecure-sze7ee3p!19w+$k8^8m64*8l@*+pr59gk+!mpus143_^94y&x1"

ALLOWED_HOSTS = []

# Static files root in nginx-directory. If changed here, must be changed in
# nginx config as well.
STATIC_ROOT = "/var/www/kampanile3/static/"

LANGUAGE_CODE = "de-de"
TIME_ZONE = "Europe/Berlin"

# The Directorium instance used for the corresponding conditions of the
# `carillon.models.Rule` model.
DIRECTORIUM = Directorium.from_cache(calendar="koeln")

# Login via Authelia (if AUTHELIA_URL is not set, only local accounts are used),
# see README. AUTHELIA_PROXY is the IP address of the reverse proxy that checks
# the login; the headers with the user are ignored from anywhere else.
AUTHELIA_URL = None  # "https://auth.example.org"
AUTHELIA_PROXY = None  # "192.168.0.2"
# Address of Kampanile behind a reverse proxy with HTTPS; add its hostname to
# ALLOWED_HOSTS as well.
CSRF_TRUSTED_ORIGINS = []  # ["https://kampanile.example.org"]

# MQTT-Settings (if MQTT_HOST is not set, MQTT-functionality is disabled)
MQTT_HOST = "localhost"
MQTT_PORT = 1883
MQTT_USERNAME = None
MQTT_PASSWORD = None

MQTT_DEVICE_NAME = "Kampanile"
MQTT_DEVICE_IDENTIFIERS = "kampanile"

# Whether to enable GPIO functionality (e.g. on a raspberry pi)
GPIO = False
