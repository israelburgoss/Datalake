import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  ElementRef,
  HostListener,
  OnDestroy,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Observable } from 'rxjs';

import { Api, ArchivoInfo, Opciones, ResumenSuscriptores, Trabajo } from './api';

const MESES = [
  'Enero',
  'Febrero',
  'Marzo',
  'Abril',
  'Mayo',
  'Junio',
  'Julio',
  'Agosto',
  'Septiembre',
  'Octubre',
  'Noviembre',
  'Diciembre',
];

const TERMINALES = new Set(['completado', 'fallido', 'cancelado']);

function hoyIso(): string {
  const ahora = new Date();
  const mes = String(ahora.getMonth() + 1).padStart(2, '0');
  const dia = String(ahora.getDate()).padStart(2, '0');
  return `${ahora.getFullYear()}-${mes}-${dia}`;
}

const TIPOS: Record<string, string> = {
  archivo: 'Por archivo',
  suscriptor: 'Por suscriptor',
  completo: 'Completo',
  envio: 'Enviar XML',
};

@Component({
  selector: 'app-root',
  imports: [FormsModule, DatePipe],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App implements OnDestroy {
  private api = inject(Api);
  private terminal = viewChild<ElementRef<HTMLElement>>('terminal');
  private entradaArchivo = viewChild<ElementRef<HTMLInputElement>>('entradaArchivo');
  private timer: ReturnType<typeof setInterval>;
  private desde = 0;
  private consultando = new Set<string>();

  readonly meses = MESES;
  readonly tipoActivo = signal<'archivo' | 'suscriptor' | 'completo' | 'envio'>('archivo');
  readonly modoEnvio = signal<'clave' | 'rango'>('clave');
  readonly opciones = signal<Opciones | null>(null);
  readonly trabajo = signal<Trabajo | null>(null);
  readonly lineas = signal<string[]>([]);
  readonly archivos = signal<ArchivoInfo[]>([]);
  readonly recientes = signal<Trabajo[]>([]);
  readonly error = signal('');
  readonly enviando = signal(false);
  readonly detallePorSuscriptor = signal<ResumenSuscriptores | null>(null);
  readonly mostrarResumen = signal(false);
  readonly cargandoResumen = signal(false);
  readonly suscriptorAbierto = signal<string | null>(null);

  idSuscriptor = '';
  anioSuscriptor = new Date().getFullYear();
  mesDesde = new Date().getMonth() + 1;
  mesHasta = new Date().getMonth() + 1;
  anioCompleto = new Date().getFullYear();
  archivo: File | null = null;
  idArchivo = '';
  idEnvio = '';
  claveEnvio = '';
  desdeEnvio = hoyIso();
  hastaEnvio = hoyIso();

  constructor() {
    this.api.opciones().subscribe({
      next: (opciones) => {
        this.opciones.set(opciones);
        const actual =
          opciones.anios.find((opcion) => opcion.anio === new Date().getFullYear()) ??
          opciones.anios.at(-1);
        if (actual) {
          const ultimo = actual.meses.at(-1) ?? 1;
          this.anioSuscriptor = actual.anio;
          this.anioCompleto = actual.anio;
          this.mesDesde = ultimo;
          this.mesHasta = ultimo;
        }
      },
      error: (error) => this.mostrarError(error),
    });

    this.recargarRecientes();
    this.timer = setInterval(() => this.actualizar(), 1500);
  }

  ngOnDestroy(): void {
    clearInterval(this.timer);
  }

  mesesSuscriptor(): number[] {
    return (
      this.opciones()?.anios.find((opcion) => opcion.anio === this.anioSuscriptor)?.meses ?? []
    );
  }

  mesesHasta(): number[] {
    return this.mesesSuscriptor().filter((mes) => mes >= this.mesDesde);
  }

  cambiarAnio(anio: number): void {
    this.anioSuscriptor = anio;
    const meses = this.mesesSuscriptor();
    if (!meses.includes(this.mesDesde)) {
      this.mesDesde = meses.at(-1) ?? 1;
    }
    if (this.mesHasta < this.mesDesde) {
      this.mesHasta = this.mesDesde;
    }
  }

  cambiarMesDesde(mes: number): void {
    this.mesDesde = mes;
    if (this.mesHasta < mes) {
      this.mesHasta = mes;
    }
  }

  elegirArchivo(event: Event): void {
    const entrada = event.target as HTMLInputElement;
    this.archivo = entrada.files?.[0] ?? null;
  }

  enviarArchivo(): void {
    if (!this.archivo) {
      this.error.set('Elegí un archivo .txt o .xlsx.');
      return;
    }
    this.crear(this.api.crearArchivo(this.archivo, this.idArchivo.trim() || null), () => {
      this.archivo = null;
      this.idArchivo = '';
      const entrada = this.entradaArchivo()?.nativeElement;
      if (entrada) {
        entrada.value = '';
      }
    });
  }

  enviarSuscriptor(): void {
    const id = this.idSuscriptor.trim();
    if (!id) {
      this.error.set('Ingresá el ID del suscriptor.');
      return;
    }
    this.crear(
      this.api.crearSuscriptor({
        id_suscriptor: id,
        anio: this.anioSuscriptor,
        mes_desde: this.mesDesde,
        mes_hasta: this.mesHasta,
      }),
    );
  }

  enviarCompleto(): void {
    this.crear(this.api.crearCompleto(this.anioCompleto));
  }

  enviarEnvio(): void {
    const id = this.idEnvio.trim();
    if (!id) {
      this.error.set('Ingresá el ID del suscriptor.');
      return;
    }

    if (this.modoEnvio() === 'clave') {
      const clave = this.claveEnvio.trim();
      if (!/^\d{49}$/.test(clave)) {
        this.error.set('La clave debe tener 49 dígitos.');
        return;
      }
      this.crear(this.api.crearEnvio({ id_suscriptor: id, clave }), () => {
        this.claveEnvio = '';
      });
      return;
    }

    if (!this.desdeEnvio || !this.hastaEnvio) {
      this.error.set('Elegí las fechas desde y hasta.');
      return;
    }
    if (this.desdeEnvio > this.hastaEnvio) {
      this.error.set('La fecha desde no puede ser mayor que la hasta.');
      return;
    }
    const aviso = `¿Enviar todos los XML VAS entre ${this.desdeEnvio} y ${this.hastaEnvio}? Se reemplazan los que ya existan.`;
    if (!confirm(aviso)) {
      return;
    }
    this.crear(
      this.api.crearEnvio({
        id_suscriptor: id,
        desde: this.desdeEnvio,
        hasta: this.hastaEnvio,
      }),
    );
  }

  abrir(trabajo: Trabajo): void {
    if (this.trabajo()?.id === trabajo.id) {
      this.trabajo.set(trabajo);
      this.cargarArchivos(trabajo.id);
      return;
    }
    this.trabajo.set(trabajo);
    this.lineas.set([]);
    this.archivos.set([]);
    this.error.set('');
    this.desde = 0;
    this.cargarLog(trabajo.id);
    this.cargarArchivos(trabajo.id);
  }

  cancelar(): void {
    const trabajo = this.trabajo();
    if (!trabajo || !confirm('¿Cancelar el trabajo en curso?')) {
      return;
    }
    this.api.cancelar(trabajo.id).subscribe({
      next: (actual) => {
        this.trabajo.set(actual);
        this.cargarLog(actual.id);
        this.cargarArchivos(actual.id);
        this.recargarRecientes();
      },
      error: (error) => this.mostrarError(error),
    });
  }

  reanudar(): void {
    const trabajo = this.trabajo();
    if (!trabajo || !this.puedeReanudar(trabajo)) {
      return;
    }
    this.api.reanudar(trabajo.id).subscribe({
      next: (actual) => {
        this.abrir(actual);
        this.recargarRecientes();
      },
      error: (error) => this.mostrarError(error),
    });
  }

  puedeReanudar(trabajo: Trabajo): boolean {
    return (
      ['completo', 'envio'].includes(trabajo.tipo) &&
      ['fallido', 'cancelado'].includes(trabajo.estado)
    );
  }

  abrirResumen(trabajo: Trabajo): void {
    if (trabajo.tipo !== 'completo') {
      return;
    }
    this.mostrarResumen.set(true);
    this.cargandoResumen.set(true);
    this.suscriptorAbierto.set(null);
    this.api.resumenSuscriptores(trabajo.id).subscribe({
      next: (datos) => {
        this.detallePorSuscriptor.set(datos);
        this.cargandoResumen.set(false);
      },
      error: (error) => {
        this.cargandoResumen.set(false);
        this.mostrarError(error);
      },
    });
  }

  cerrarResumen(): void {
    this.mostrarResumen.set(false);
    this.suscriptorAbierto.set(null);
  }

  abrirSuscriptor(id: string): void {
    this.suscriptorAbierto.set(id);
  }

  volverResumen(): void {
    this.suscriptorAbierto.set(null);
  }

  @HostListener('document:keydown.escape')
  cerrarConEscape(): void {
    this.cerrarResumen();
  }

  estadosResumen(): string[] {
    return ['OK', 'OK-FIRMADO', 'NOT FOUND'];
  }

  filasResumen(): { id: string; conteo: Record<string, number>; total: number }[] {
    const datos = this.detallePorSuscriptor()?.por_suscriptor ?? {};
    return Object.entries(datos)
      .map(([id, conteo]) => ({
        id,
        conteo,
        total: Object.values(conteo).reduce((suma, cantidad) => suma + cantidad, 0),
      }))
      .sort((a, b) => Number(a.id) - Number(b.id));
  }

  totalResumen(): Record<string, number> {
    const totales: Record<string, number> = {};
    for (const fila of this.filasResumen()) {
      for (const [estado, cantidad] of Object.entries(fila.conteo)) {
        totales[estado] = (totales[estado] ?? 0) + cantidad;
      }
    }
    return totales;
  }

  totalGeneralResumen(): number {
    return Object.values(this.totalResumen()).reduce((suma, cantidad) => suma + cantidad, 0);
  }

  mesesResumen(): { mes: string; conteo: Record<string, number>; total: number }[] {
    const id = this.suscriptorAbierto();
    const datos = (id ? this.detallePorSuscriptor()?.por_suscriptor_mes?.[id] : {}) ?? {};
    return Object.entries(datos)
      .map(([mes, conteo]) => ({
        mes,
        conteo,
        total: Object.values(conteo).reduce((suma, cantidad) => suma + cantidad, 0),
      }))
      .sort((a, b) => Number(a.mes) - Number(b.mes));
  }

  nombreMes(mes: string): string {
    return MESES[Number(mes) - 1] ?? mes;
  }

  totalMeses(): Record<string, number> {
    const totales: Record<string, number> = {};
    for (const fila of this.mesesResumen()) {
      for (const [estado, cantidad] of Object.entries(fila.conteo)) {
        totales[estado] = (totales[estado] ?? 0) + cantidad;
      }
    }
    return totales;
  }

  totalGeneralMeses(): number {
    return Object.values(this.totalMeses()).reduce((suma, cantidad) => suma + cantidad, 0);
  }

  porcentaje(): number {
    const progreso = this.trabajo()?.progreso;
    if (!progreso?.total) {
      return 0;
    }
    return Math.min(100, Math.round((progreso.actual * 100) / progreso.total));
  }

  resumen(trabajo: Trabajo): { estado: string; cantidad: number }[] {
    return Object.entries(trabajo.resumen).map(([estado, cantidad]) => ({
      estado,
      cantidad,
    }));
  }

  esTerminal(estado: string): boolean {
    return TERMINALES.has(estado);
  }

  tipoEtiqueta(tipo: string): string {
    return TIPOS[tipo] ?? tipo;
  }

  formatoBytes(bytes: number): string {
    if (bytes < 1024) {
      return `${bytes} B`;
    }
    if (bytes < 1024 * 1024) {
      return `${(bytes / 1024).toFixed(1)} KB`;
    }
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  urlDescarga(id: string): string {
    return this.api.urlDescarga(id);
  }

  private crear(observable: Observable<Trabajo>, alCrear?: () => void): void {
    this.enviando.set(true);
    this.error.set('');
    observable.subscribe({
      next: (trabajo) => {
        this.enviando.set(false);
        alCrear?.();
        this.abrir(trabajo);
        this.recargarRecientes();
      },
      error: (error) => {
        this.enviando.set(false);
        this.mostrarError(error);
      },
    });
  }

  private actualizar(): void {
    const trabajo = this.trabajo();
    if (!trabajo || TERMINALES.has(trabajo.estado)) {
      return;
    }

    this.api.detalle(trabajo.id).subscribe({
      next: (actual) => {
        const anterior = this.trabajo();
        if (anterior?.id !== actual.id) {
          return;
        }
        this.trabajo.set(actual);
        this.cargarLog(actual.id);
        if (TERMINALES.has(actual.estado)) {
          this.cargarArchivos(actual.id);
          this.recargarRecientes();
        } else if (actual.progreso.actual !== anterior.progreso.actual) {
          this.cargarArchivos(actual.id);
        }
      },
      error: () => {
        // Un trabajo vencido o borrado deja de refrescarse sin romper la pantalla.
      },
    });
  }

  private cargarLog(id: string): void {
    if (this.consultando.has(id)) {
      return;
    }
    this.consultando.add(id);
    this.api.log(id, this.desde).subscribe({
      next: (respuesta) => {
        this.consultando.delete(id);
        if (this.trabajo()?.id !== id) {
          return;
        }
        if (respuesta.lineas.length) {
          this.lineas.update((previas) => [...previas, ...respuesta.lineas]);
          this.desplazar();
        }
        this.desde = respuesta.siguiente;
      },
      error: (error) => {
        this.consultando.delete(id);
        if (this.trabajo()?.id === id) {
          this.mostrarError(error);
        }
      },
    });
  }

  private cargarArchivos(id: string): void {
    this.api.archivos(id).subscribe({
      next: (respuesta) => {
        if (this.trabajo()?.id === id) {
          this.archivos.set(respuesta.archivos);
        }
      },
      error: (error) => this.mostrarError(error),
    });
  }

  private recargarRecientes(): void {
    this.api.listar().subscribe({
      next: (trabajos) => this.recientes.set(trabajos),
      error: (error) => this.mostrarError(error),
    });
  }

  private desplazar(): void {
    const terminal = this.terminal()?.nativeElement;
    if (!terminal) {
      return;
    }
    const seguir =
      terminal.scrollHeight - terminal.scrollTop - terminal.clientHeight < 80;
    if (!seguir) {
      return;
    }
    requestAnimationFrame(() => terminal.scrollTo({ top: terminal.scrollHeight }));
  }

  private mostrarError(error: unknown): void {
    if (error instanceof HttpErrorResponse) {
      const detalle = error.error?.detail;
      if (Array.isArray(detalle)) {
        this.error.set(detalle.map((item) => item?.msg ?? String(item)).join('. '));
        return;
      }
      if (typeof detalle === 'string') {
        this.error.set(detalle);
        return;
      }
      if (error.status === 0) {
        this.error.set('No se pudo conectar con la API.');
        return;
      }
    }
    this.error.set('Ocurrió un error inesperado.');
  }
}
