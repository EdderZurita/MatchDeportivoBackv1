#!/usr/bin/env bash
# Salir inmediatamente si ocurre un error
set -o errexit

# Solo paquetes ya compilados: así la instalación no ejecuta scripts de ningún paquete.
pip install --only-binary=:all: -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate
# Borra de la base los tokens de sesión ya vencidos (si no, la tabla crece sin límite).
# Si falla, no se corta el despliegue: es solo mantenimiento.
python manage.py flushexpiredtokens || echo "Aviso: no se pudo limpiar los tokens vencidos"
