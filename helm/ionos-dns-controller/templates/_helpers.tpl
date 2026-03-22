{{/*
Expand the name of the chart.
*/}}
{{- define "ionos-dns-controller.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this.
If release name contains the chart name it will be used as a full name.
*/}}
{{- define "ionos-dns-controller.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart label.
*/}}
{{- define "ionos-dns-controller.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "ionos-dns-controller.labels" -}}
helm.sh/chart: {{ include "ionos-dns-controller.chart" . }}
{{ include "ionos-dns-controller.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "ionos-dns-controller.selectorLabels" -}}
app.kubernetes.io/name: {{ include "ionos-dns-controller.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "ionos-dns-controller.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "ionos-dns-controller.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
Name of the secret holding the IONOS API key
*/}}
{{- define "ionos-dns-controller.secretName" -}}
{{- if .Values.ionosApi.existingSecret }}
{{- .Values.ionosApi.existingSecret }}
{{- else }}
{{- include "ionos-dns-controller.fullname" . }}-api-credentials
{{- end }}
{{- end }}
