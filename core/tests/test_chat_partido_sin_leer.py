"""Mensajes sin leer del chat de cada partido (número en Actividades, detalle y chat)."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Actividad, Amistad, Inscripcion, LecturaChatActividad, Mensaje, Usuario


def usuario(nombre, **kw):
    return Usuario.objects.create_user(username=nombre, email=f'{nombre}@t.cl', password='Clave12345', **kw)


def cliente(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


class ChatPartidoSinLeerTests(TestCase):
    def setUp(self):
        self.org = usuario('org', es_premium=True)
        self.ana = usuario('ana')
        self.beto = usuario('beto')
        self.act = self.crear_actividad()
        Inscripcion.objects.create(actividad=self.act, usuario=self.ana, estado='CONFIRMADA')

    def crear_actividad(self, **kw):
        datos = dict(
            organizador=self.org, titulo='Pichanga', deporte='FUTBOL', direccion='C', comuna='S',
            latitud='-33.5', longitud='-70.6', cupos_totales=6,
            fecha_hora=timezone.now() + timedelta(days=2),
        )
        datos.update(kw)
        return Actividad.objects.create(**datos)

    def escribir(self, autor, texto='hola', act=None):
        return Mensaje.objects.create(actividad=act or self.act, usuario=autor, contenido=texto)

    def sin_leer(self, u):
        r = cliente(u).get('/api/mensajes/sin-leer/')
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def test_los_mensajes_de_otros_cuentan_por_partido(self):
        self.escribir(self.org)
        self.escribir(self.org)
        datos = self.sin_leer(self.ana)
        self.assertEqual(datos['por_actividad'], {str(self.act.id): 2})
        self.assertEqual(datos['total_actividades'], 2)

    def test_los_mensajes_propios_no_cuentan(self):
        self.escribir(self.ana)
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 0)

    def test_el_organizador_tambien_cuenta(self):
        self.escribir(self.ana)
        self.assertEqual(self.sin_leer(self.org)['por_actividad'], {str(self.act.id): 1})

    def test_abrir_el_chat_los_marca_como_leidos(self):
        self.escribir(self.org)
        r = cliente(self.ana).get(f'/api/mensajes/?actividad_id={self.act.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 0)
        self.escribir(self.org, 'otro')
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 1)

    def test_lo_anterior_a_unirse_no_cuenta(self):
        self.escribir(self.org, 'antes de que llegara beto')
        Inscripcion.objects.create(actividad=self.act, usuario=self.beto, estado='CONFIRMADA')
        self.assertEqual(self.sin_leer(self.beto)['total_actividades'], 0)
        self.escribir(self.org, 'despues')
        self.assertEqual(self.sin_leer(self.beto)['total_actividades'], 1)

    def test_pendiente_o_rechazado_no_cuenta(self):
        Inscripcion.objects.create(actividad=self.act, usuario=self.beto, estado='PENDIENTE')
        self.escribir(self.org)
        self.assertEqual(self.sin_leer(self.beto)['total_actividades'], 0)

    def test_al_salir_o_ser_expulsado_deja_de_contar_y_al_volver_empieza_en_cero(self):
        insc = Inscripcion.objects.get(actividad=self.act, usuario=self.ana)
        insc.estado = 'CANCELADA'
        insc.save()
        self.escribir(self.org, 'mientras estaba fuera')
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 0)
        self.assertFalse(LecturaChatActividad.objects.filter(usuario=self.ana, actividad=self.act).exists())
        insc.estado = 'CONFIRMADA'
        insc.save()
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 0)
        self.escribir(self.org, 'ya de vuelta')
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 1)

    def test_partidos_cancelados_o_terminados_hace_mas_de_un_dia_no_cuentan(self):
        cancelada = self.crear_actividad(titulo='Cancelada')
        Inscripcion.objects.create(actividad=cancelada, usuario=self.ana, estado='CONFIRMADA')
        vieja = self.crear_actividad(titulo='Vieja', fecha_hora=timezone.now() - timedelta(days=2))
        Inscripcion.objects.create(actividad=vieja, usuario=self.ana, estado='CONFIRMADA')
        self.escribir(self.org, act=cancelada)
        self.escribir(self.org, act=vieja)
        Actividad.objects.filter(pk=cancelada.pk).update(estado='CANCELADA')
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 0)

    def test_un_mensaje_borrado_ya_no_cuenta(self):
        m = self.escribir(self.org)
        m.delete()
        self.assertEqual(self.sin_leer(self.ana)['total_actividades'], 0)

    def test_los_partidos_son_independientes(self):
        otra = self.crear_actividad(titulo='Otra')
        Inscripcion.objects.create(actividad=otra, usuario=self.ana, estado='CONFIRMADA')
        self.escribir(self.org, act=otra)
        self.assertEqual(self.sin_leer(self.ana)['por_actividad'], {str(otra.id): 1})

    def test_los_amigos_siguen_aparte(self):
        Amistad.objects.create(solicitante=self.ana, receptor=self.beto, estado='ACEPTADA')
        Mensaje.objects.create(usuario=self.beto, receptor=self.ana, contenido='hola')
        self.escribir(self.org)
        datos = self.sin_leer(self.ana)
        self.assertEqual(datos['total'], 1)
        self.assertEqual(datos['por_amigo'], {str(self.beto.id): 1})
        self.assertEqual(datos['total_actividades'], 1)

    def test_abrir_un_chat_ajeno_sigue_prohibido_y_no_toca_nada(self):
        r = cliente(self.beto).get(f'/api/mensajes/?actividad_id={self.act.id}')
        self.assertEqual(r.status_code, 403)
        self.assertFalse(LecturaChatActividad.objects.filter(usuario=self.beto).exists())
