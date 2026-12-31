# kampanile3

A customizable chime with web interface.

## Carillon

To use the carillon via [GrandOrgue](https://github.com/GrandOrgue/grandorgue),
see the [additional information](carillon/README.md) provided in the `carillon`
subdirectory.

## Development

The tools are managed by [mise](https://mise.jdx.dev), which also creates and
activates the virtual environment. Compiling the translations requires
`gettext`.

Loading the sample data requires a MIDI output. On macOS, enable the IAC driver
in the MIDI Studio of the Audio MIDI Setup.

To start development, run the following commands:

```bash
git clone git@github.com:MatthiasGi/kampanile3.git
cd kampanile3

mise trust
mise install
uv pip install -e ".[development]"

prek install

cd kampanile3
cp kampanile3/settings/local.example.py kampanile3/settings/local.py

npm install
python manage.py migrate
python manage.py createsuperuser
python manage.py loaddata sample
python manage.py compilemessages
```

Then adjust `kampanile3/settings/local.py` to your needs and run the server:

```bash
python manage.py runserver 0.0.0.0:8000
```

Without an MQTT broker, the server logs a `ConnectionRefusedError` on startup
but keeps running. Set `MQTT_HOST = None` to disable MQTT.

### Home Assistant

Kampanile announces itself via
[MQTT discovery](https://www.home-assistant.io/integrations/mqtt/), so its
entities appear in Home Assistant automatically. They become unavailable if
Kampanile loses its connection. Each active GPIO input is published as an event
entity; select its type, e.g. doorbell, in the settings of the input.

### User interface

Use Bootstrap classes first and put custom styles into
`kampanile3/frontend/static/frontend/app.css`, based on the variables in
`theme.css`. The files `theme.css`, `theme.js` and the icons next to them are
copies of a shared design and must not be edited here. Icons are taken from
[Material Design Icons](https://pictogrammers.com/library/mdi/) only. The
version stays visible in the footer.

## Production

For production, we assume a Nginx reverse proxy in front of Gunicorn. The Nginx
is used as a reverse proxy and to serve static files.

### Server settings

Prepare the virtual environment and install the production dependencies:

```bash
git clone git@github.com:MatthiasGi/kampanile3.git
cd kampanile3

python -m venv .venv
source .venv/bin/activate
pip install -e .[production]

cd kampanile3
python manage.py migrate
python manage.py createsuperuser

npm install
python manage.py collectstatic --noinput
python manage.py compilemessages

cp kampanile3/settings/local.example.py kampanile3/settings/local.py
```

Modify `kampanile3/settings/local.py` to your needs.

A deployment for Raspberry Pi is described
[in the deployment section](deployment/README.md).
