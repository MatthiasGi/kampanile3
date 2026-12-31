def post_worker_init(worker):
    from carillon.lib import init_schedule
    from django.conf import settings

    init_schedule()

    if settings.MQTT_HOST:
        from mqtt.lib import init_mqtt_thread

        init_mqtt_thread()

    if settings.GPIO:
        from gpio.lib import init_thread

        init_thread()
