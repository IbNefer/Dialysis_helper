// Tipos de la API de DP-Hogar (ver Dialysis_helper/docs/openapi.yaml).

export type RoleCode = 'administrador' | 'doctor' | 'paciente' | 'cuidador'
export type Severity = 'info' | 'attention' | 'urgent'
export type PatientStatus = 'urgente' | 'atencion' | 'estable'
export type AlertState = 'nueva' | 'revisada' | 'atendida'

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] }

export type User = {
  id: string
  correo: string
  nombre: string
  telefono: string
  rol: { codigo: RoleCode; nombre: string } | null
  activo: boolean
  mfa_activo: boolean
  perfil_doctor?: { especialidad: string; centro: string } | null
}

export type LoginResponse =
  | { access: string; refresh: string }
  | { mfa_requerido: true; mfa_configurado: boolean; desafio: string; expira_en: string }

export type MfaSetup = { secreto: string; uri: string; qr_svg: string }

export type WebSession = { access: string; user: User }

export type PatientListItem = {
  id: string
  nombre: string
  correo: string
  telefono: string
  fecha_nacimiento: string | null
  edad: number | null
  activo: boolean
  doctor_nombre: string | null
  sexo: 'F' | 'M' | 'O' | ''
  fecha_inicio_dialisis: string | null
  modalidad: 'DPCA' | 'DPA' | null
  cuidador: { nombre: string; relacion: string } | null
  estado: PatientStatus
  cumplimiento_pct: number | null
  ultimo_registro: string | null
  alertas_pendientes: number
  alertas_urgentes: number
  ultimo_intercambio: string | null
  consentimiento_vigente: boolean
}

export type PatientDetail = PatientListItem & {
  doctor: { id: string; nombre: string; especialidad: string; centro: string } | null
  cuidadores: { id: string; nombre: string; relacion: string; activo: boolean }[]
  consentimiento: { version: string; aceptado_en: string; aceptado_por: string } | null
}

export type Alert = {
  id: string
  paciente: string
  paciente_nombre: string
  severidad: Severity
  categoria: string
  mensaje: string
  regla: string
  regla_display: string
  version_regla: string
  repeticiones: number
  estado: AlertState
  accion_tomada: string
  creada_en: string
}

type AlertCounts = { total: number; urgent: number; attention: number; info: number }

export type Summary = {
  periodo_dias: number
  pacientes_activos: number
  pacientes_con_plan: number
  sin_registros_48h: number
  cumplimiento_promedio_pct: number | null
  cumplimiento_anterior_pct: number | null
  estado_pacientes: Record<PatientStatus, number>
  alertas_urgentes_abiertas: number
  alertas_pendientes: AlertCounts
  alertas_por_atender: AlertCounts
}

export type RecordsByDay = { fecha: string; registros: number }[]

export type Invitation = {
  id: string
  correo: string
  nombre: string
  rol_destino: RoleCode
  expira_en: string
  codigo?: string
}
