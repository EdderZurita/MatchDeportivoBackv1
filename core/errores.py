"""Errores de la API: mensajes claros en español neutro y un código estable.

Qué hace el manejador:
- Reemplaza los textos automáticos de Django REST Framework y de SimpleJWT (algunos en
  inglés o muy técnicos) por frases que entiende cualquier persona.
- Agrega `code` (estable, para que la app decida qué hacer sin leer el texto).
- Respeta los mensajes propios de la app: solo se tocan los textos automáticos.
- Los errores de formulario conservan su forma por campo ({"campo": ["mensaje"]}).
"""
import math
import re

from django.core.exceptions import PermissionDenied as PermisoDenegadoDjango
from django.http import Http404
from rest_framework import exceptions, fields, relations, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.validators import UniqueValidator
from rest_framework.views import exception_handler as manejador_de_drf
from rest_framework_simplejwt.views import TokenObtainPairView

MENSAJE_SESION = 'Tu sesión expiró. Vuelve a iniciar sesión.'
MENSAJE_CREDENCIALES = 'Usuario o contraseña incorrectos.'
MENSAJE_SIN_PERMISO = 'No tienes permiso para hacer esto.'
MENSAJE_NO_ENCONTRADO = 'No encontramos lo que buscabas.'
MENSAJE_ACCION = 'Esta acción no está disponible.'
MENSAJE_DATOS = 'No pudimos entender los datos enviados.'
MENSAJE_LIMITE = 'Demasiados intentos. Espera un momento e inténtalo de nuevo.'
MENSAJE_PAGINA = 'No hay más resultados.'

# Mensajes automáticos de campos (texto por defecto de DRF -> frase propia).
# Solo se reemplaza cuando el texto es el de DRF; los mensajes propios no se tocan.
_VALOR_INVALIDO = 'El valor ingresado no es válido.'
_PLANTILLAS_CAMPO = [
    (fields.Field.default_error_messages['required'], 'Este dato es obligatorio.'),
    (fields.Field.default_error_messages['null'], 'Este dato es obligatorio.'),
    (fields.CharField.default_error_messages['blank'], 'Este dato no puede quedar vacío.'),
    (fields.CharField.default_error_messages['invalid'], _VALOR_INVALIDO),
    (fields.IntegerField.default_error_messages['invalid'], _VALOR_INVALIDO),
    (fields.FloatField.default_error_messages['invalid'], _VALOR_INVALIDO),
    (fields.DecimalField.default_error_messages['invalid'], _VALOR_INVALIDO),
    (fields.BooleanField.default_error_messages['invalid'], _VALOR_INVALIDO),
    (fields.EmailField.default_error_messages['invalid'], 'Escribe un correo electrónico válido.'),
    (fields.URLField.default_error_messages['invalid'], _VALOR_INVALIDO),
    (fields.DateTimeField.default_error_messages['invalid'], 'La fecha y hora no tienen un formato válido.'),
    (fields.DateField.default_error_messages['invalid'], 'La fecha no tiene un formato válido.'),
    (fields.TimeField.default_error_messages['invalid'], 'La hora no tiene un formato válido.'),
    (fields.ChoiceField.default_error_messages['invalid_choice'], 'La opción elegida no es válida.'),
    (relations.PrimaryKeyRelatedField.default_error_messages['does_not_exist'], 'La opción elegida no existe.'),
    (relations.PrimaryKeyRelatedField.default_error_messages['incorrect_type'], _VALOR_INVALIDO),
    (UniqueValidator.message, 'Ya existe un registro con este valor.'),
]
_PLANTILLAS_CON_NUMERO = [
    (fields.CharField.default_error_messages['max_length'], 'No puede tener más de {n} caracteres.'),
    (fields.CharField.default_error_messages['min_length'], 'Debe tener al menos {n} caracteres.'),
    (fields.IntegerField.default_error_messages['max_value'], 'El valor no puede ser mayor que {n}.'),
    (fields.IntegerField.default_error_messages['min_value'], 'El valor no puede ser menor que {n}.'),
]


def _prefijo(plantilla):
    """Parte fija de un texto de DRF (lo que va antes del primer {marcador})."""
    return str(plantilla).split('{')[0]


def traducir_texto(texto):
    """Devuelve la frase propia si `texto` es un mensaje automático de DRF; si no, el mismo texto."""
    texto = str(texto)
    for plantilla, nuevo in _PLANTILLAS_CAMPO:
        prefijo = _prefijo(plantilla)
        if prefijo and texto.startswith(prefijo):
            return nuevo
    for plantilla, nuevo in _PLANTILLAS_CON_NUMERO:
        prefijo = _prefijo(plantilla)
        if prefijo and texto.startswith(prefijo):
            numero = re.search(r'\d+', texto[len(prefijo):])
            return nuevo.format(n=numero.group(0) if numero else '')
    return texto


def _traducir_estructura(datos):
    if isinstance(datos, dict):
        return {clave: _traducir_estructura(valor) for clave, valor in datos.items()}
    if isinstance(datos, (list, tuple)):
        return [_traducir_estructura(valor) for valor in datos]
    return traducir_texto(datos)


def _codigo_de(exc):
    codigos = exc.get_codes()
    if isinstance(codigos, dict):
        codigos = codigos.get('detail', '')
    return codigos if isinstance(codigos, str) else ''


def _texto_de(exc):
    detalle = exc.detail
    if isinstance(detalle, dict):
        detalle = detalle.get('detail', '')
    return str(detalle)


def clasificar(exc, vista=None):
    """(mensaje, código) para los errores con texto automático; None si se respeta el texto propio."""
    if isinstance(exc, exceptions.NotAuthenticated):
        return MENSAJE_SESION, 'sesion_expirada'
    if isinstance(exc, exceptions.AuthenticationFailed):
        if isinstance(vista, TokenObtainPairView):
            return MENSAJE_CREDENCIALES, 'credenciales_invalidas'
        return MENSAJE_SESION, 'sesion_expirada'
    if isinstance(exc, exceptions.PermissionDenied):
        if _texto_de(exc) == str(exc.default_detail):
            return MENSAJE_SIN_PERMISO, 'sin_permiso'
        return None
    if isinstance(exc, exceptions.NotFound):
        if _texto_de(exc) == str(PageNumberPagination.invalid_page_message):
            return MENSAJE_PAGINA, 'pagina_invalida'
        return MENSAJE_NO_ENCONTRADO, 'no_encontrado'
    if isinstance(exc, exceptions.MethodNotAllowed):
        return MENSAJE_ACCION, 'accion_no_disponible'
    if isinstance(exc, (exceptions.NotAcceptable, exceptions.UnsupportedMediaType, exceptions.ParseError)):
        return MENSAJE_DATOS, 'datos_invalidos'
    if isinstance(exc, exceptions.Throttled):
        return MENSAJE_LIMITE, 'demasiados_intentos'
    return None


def manejador_de_errores(exc, context):
    """Manejador de excepciones de DRF (REST_FRAMEWORK['EXCEPTION_HANDLER'])."""
    # Django lanza Http404 (get_object_or_404) y su propio PermissionDenied: se pasan a los de DRF
    # para tratarlos igual (y no mostrar textos en inglés como "No Actividad matches the given query").
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermisoDenegadoDjango):
        exc = exceptions.PermissionDenied()

    respuesta = manejador_de_drf(exc, context)
    if respuesta is None:
        return None  # error no controlado: lo maneja Django (500)

    if isinstance(exc, exceptions.ValidationError):
        datos = _traducir_estructura(respuesta.data)
        # Errores con la forma {"detail": "..."}: se les agrega código; los de campo no cambian de forma.
        if isinstance(datos, dict) and 'detail' in datos and 'code' not in datos:
            datos['code'] = 'datos_invalidos'
        respuesta.data = datos
        return respuesta

    clasificado = clasificar(exc, context.get('view'))
    if clasificado is not None:
        mensaje, codigo = clasificado
    else:
        mensaje, codigo = _texto_de(exc), _codigo_de(exc) or 'error'
        if isinstance(exc, exceptions.PermissionDenied):
            codigo = 'sin_permiso'

    datos = {'detail': mensaje, 'code': codigo}
    if isinstance(exc, exceptions.Throttled) and exc.wait:
        datos['espera_segundos'] = int(math.ceil(exc.wait))
    respuesta.data = datos
    return respuesta


def error_api(detalle, codigo, estado=status.HTTP_400_BAD_REQUEST):
    """Respuesta de error armada a mano, con la misma forma que el resto: {"detail", "code"}."""
    return Response({'detail': detalle, 'code': codigo}, status=estado)
