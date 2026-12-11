# Qué va en cada carpeta

Criterios para elegir carpeta y nombre. Las reglas exactas (regex, extensiones) están en
`config/sharepoint.yaml` y las devuelve la tool `convencion`; aquí va lo que una regex no puede
decir. **Ajusta este archivo a la estructura real del sitio.**

## Estructura

```text
<raíz>/
  <CLIENTE>/                 clave en mayúsculas: ACME, IZAKAYA
    <AAAA>-<proyecto>/       año de inicio y nombre corto: 2026-portal-clientes
      Contratos/             contratos, anexos firmados, NDA, órdenes de compra
      Minutas/               minutas y acuerdos de reuniones
      Entregables/           lo que se entrega al cliente: manuales, reportes, builds
      Facturas/              facturas y comprobantes de pago
```

## Nombres de archivo

`AAAA-MM-DD_descripcion-corta_vN.ext`

- **Fecha:** la del documento (firma, reunión, entrega), no la de hoy ni la de subida.
- **Descripción:** minúsculas, sin acentos, palabras con guion: `kickoff`, `manual-usuario`.
- **Versión:** `_v1` la primera; súbela si el contenido cambia y se conserva la anterior.

## Casos dudosos

| Documento | Carpeta | Ejemplo |
| --- | --- | --- |
| Minuta de reunión con el cliente | `Minutas` | `2026-12-10_kickoff_v1.pdf` |
| Propuesta económica aceptada | `Contratos` | `2026-11-02_propuesta-economica_v2.pdf` |
| Reporte mensual enviado al cliente | `Entregables` | `2026-12-01_reporte-noviembre_v1.pdf` |
| Captura o evidencia suelta | Pregunta a la persona | — |
