// Tipos de la API de DP-Hogar (ver Dialysis_helper/docs/openapi.yaml).

export type RoleCode = 'administrador' | 'doctor' | 'paciente' | 'cuidador'
export type Severity = 'info' | 'attention' | 'urgent'
export type Effluent = 'claro' | 'turbio' | 'sanguinolento' | 'fibrina'
export type Concentration = '1.5' | '2.5' | '4.25' | 'icodextrina'

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] }

export type PatientListItem = {
  id: string
  nombre: string
  correo: string
  telefono: string
  fecha_nacimiento: string | null
  edad: number | null
  activo: boolean
  doctor_nombre: string | null
  alertas_pendientes: number
  alertas_urgentes: number
  ultimo_intercambio: string | null
  consentimiento_vigente: boolean
}

export type CaregiverLink = {
  id: string
  nombre: string
  correo: string
  telefono: string
  relacion: string
  activo: boolean
  fecha_inicio: string
}

export type PatientDetail = PatientListItem & {
  doctor: { id: string; nombre: string; especialidad: string; centro: string } | null
  cuidadores: CaregiverLink[]
  consentimiento: { version: string; aceptado_en: string; aceptado_por: string } | null
}

type RecordBase = { id: string; fecha_hora: string; registrado_por_nombre: string; creado_en: string }

export type Exchange = RecordBase & {
  paciente: string
  paciente_nombre: string
  concentracion: Concentration
  volumen_infundido_ml: number
  volumen_drenado_ml: number
  balance_ml: number
  aspecto_efluente: Effluent
  notas: string
}

export type VitalSign = RecordBase & {
  peso_kg: string | null
  presion_sistolica: number | null
  presion_diastolica: number | null
  frecuencia_cardiaca: number | null
  temperatura_c: string | null
  glucosa_mg_dl: number | null
  notas: string
}

export type FluidIntake = RecordBase & { tipo: string; cantidad_ml: number; descripcion: string }

export type Symptom = RecordBase & { tipo: string; tipo_display: string; intensidad: number; notas: string }

export type Prescription = {
  id: string
  modalidad: 'DPCA' | 'DPA'
  intercambios_por_dia: number
  horarios: string[]
  volumen_ml: number
  concentracion: Concentration
  limite_liquidos_ml: number
  notas: string
  actualizada_por_nombre: string
  actualizada_en: string
}

export type ThresholdKey =
  | 'peso_min_kg' | 'peso_max_kg' | 'sistolica_min' | 'sistolica_max' | 'diastolica_min'
  | 'diastolica_max' | 'temperatura_max_c' | 'glucosa_min' | 'glucosa_max' | 'balance_min_ml'

export type Thresholds = Record<ThresholdKey, string | number | null> & {
  actualizado_en: string | null
  efectivos: Record<ThresholdKey, string | number | null>
}

export type Alert = {
  id: string
  paciente: string
  paciente_nombre: string
  severidad: Severity
  severidad_display: string
  categoria: string
  mensaje: string
  estado: 'nueva' | 'leida' | 'atendida'
  leida_en: string | null
  atendida_por_nombre: string | null
  atendida_en: string | null
  nota_atencion: string
  creada_en: string
}

export type Summary = {
  pacientes_activos: number
  intercambios_hoy: number
  intercambios_esperados_hoy: number
  adherencia_hoy_pct: number | null
  pacientes_sin_registro_hoy: number
  alertas_pendientes: { total: number; urgent: number; attention: number; info: number }
}

export type Dashboard = {
  paciente: { id: string; nombre: string }
  fecha: string
  intercambios: { realizados: number; total: number; horario: string[] }
  peso: { hoy_kg: string | null; ayer_kg: string | null }
  peso_semana: { dia: string; kg: string }[]
  presion: { sistolica: number; diastolica: number; fecha_hora: string } | null
  temperatura_c: string | null
  balance_ml: number
  liquidos: { ingeridos_ml: number; limite_ml: number }
  pendiente: string | null
  alertas: { id: string; severidad: Severity; mensaje: string; creada_en: string; leida: boolean }[]
  consentimiento_vigente: boolean
}

export type HistoryPoint = {
  fecha: string
  peso_kg: string | null
  sistolica: number | null
  diastolica: number | null
  balance_ml: number
  intercambios: number
  liquidos_ml: number
}

export type Invitation = {
  id: string
  correo: string
  nombre: string
  rol_destino: RoleCode
  paciente: string | null
  paciente_nombre: string | null
  relacion: string
  estado: 'pendiente' | 'usada' | 'vencida' | 'revocada'
  creada_por_nombre: string
  creada_en: string
  expira_en: string
  usada_en: string | null
  revocada_en: string | null
  codigo?: string
}

export type AdminUser = {
  id: string
  correo: string
  nombre: string
  telefono: string
  rol: RoleCode
  activo: boolean
  last_login: string | null
}

export type ConsentStatus = {
  paciente: string
  version_vigente: string
  aceptado: boolean
  aceptado_en: string | null
  aceptado_por: string | null
}

export type ConsentRecord = {
  id: string
  paciente: string
  version: string
  aceptado_por_nombre: string
  aceptado_en: string
  retirado_en: string | null
}

export type DoctorListItem = {
  id: string
  nombre: string
  correo: string
  especialidad: string
  centro: string
  pacientes: number
}
