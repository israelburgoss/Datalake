import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

export interface Progreso {
  actual: number;
  total: number | null;
  unidad: string;
}

export interface Trabajo {
  id: string;
  tipo: string;
  parametros: Record<string, unknown>;
  estado: string;
  creado_en: string | null;
  iniciado_en: string | null;
  terminado_en: string | null;
  progreso: Progreso;
  resumen: Record<string, number>;
  resultado: unknown;
  error: string | null;
}

export interface LineasLog {
  lineas: string[];
  siguiente: number;
}

export interface ArchivoInfo {
  nombre: string;
  tamano: number;
}

export interface ResumenSuscriptores {
  por_suscriptor: Record<string, Record<string, number>>;
  por_suscriptor_mes: Record<string, Record<string, Record<string, number>>>;
}

export interface OpcionAnio {
  anio: number;
  meses: number[];
}

export interface Opciones {
  anios: OpcionAnio[];
  suscriptores: number;
}

export interface Suscriptor {
  id_suscriptor: string;
  anio: number;
  mes_desde: number;
  mes_hasta: number;
}

export interface Envio {
  id_suscriptor: string;
  clave?: string;
  desde?: string;
  hasta?: string;
}

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private base = '/api/trabajos';

  opciones(): Observable<Opciones> {
    return this.http.get<Opciones>(`${this.base}/opciones`);
  }

  listar(): Observable<Trabajo[]> {
    return this.http.get<Trabajo[]>(this.base);
  }

  detalle(id: string): Observable<Trabajo> {
    return this.http.get<Trabajo>(`${this.base}/${id}`);
  }

  log(id: string, desde: number): Observable<LineasLog> {
    return this.http.get<LineasLog>(`${this.base}/${id}/log`, { params: { desde } });
  }

  archivos(id: string): Observable<{ archivos: ArchivoInfo[] }> {
    return this.http.get<{ archivos: ArchivoInfo[] }>(`${this.base}/${id}/archivos`);
  }

  resumenSuscriptores(id: string): Observable<ResumenSuscriptores> {
    return this.http.get<ResumenSuscriptores>(`${this.base}/${id}/resumen-suscriptores`);
  }

  crearArchivo(archivo: File, idSuscriptor: string | null): Observable<Trabajo> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    if (idSuscriptor) {
      datos.append('id_suscriptor', idSuscriptor);
    }
    return this.http.post<Trabajo>(`${this.base}/archivo`, datos);
  }

  crearSuscriptor(datos: Suscriptor): Observable<Trabajo> {
    return this.http.post<Trabajo>(`${this.base}/suscriptor`, datos);
  }

  crearCompleto(anio: number): Observable<Trabajo> {
    return this.http.post<Trabajo>(`${this.base}/completo`, { anio });
  }

  crearEnvio(datos: Envio): Observable<Trabajo> {
    return this.http.post<Trabajo>(`${this.base}/envio`, datos);
  }

  cancelar(id: string): Observable<Trabajo> {
    return this.http.post<Trabajo>(`${this.base}/${id}/cancelar`, {});
  }

  reanudar(id: string): Observable<Trabajo> {
    return this.http.post<Trabajo>(`${this.base}/${id}/reanudar`, {});
  }

  urlDescarga(id: string): string {
    return `${this.base}/${id}/descarga`;
  }
}
