#!/usr/bin/env bash
# Salir inmediatamente si ocurre un error
set -o errexit

# Solo paquetes ya compilados: así la instalación no ejecuta scripts de ningún paquete.
pip install --only-binary=:all: -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate