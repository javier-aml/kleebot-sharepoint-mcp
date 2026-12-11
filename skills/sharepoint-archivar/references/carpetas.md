# Nomenclatura de inspecciones

Criterios para elegir carpeta y nombre en la biblioteca `inspecciones`. Las reglas exactas (regex,
extensiones, niveles) están en `config/sharepoint.yaml` y las devuelve la tool `convencion`; aquí
va lo que una regex no puede decir.

## Estructura

```text
<CLIENTE>/                    clave en mayúsculas: COMBUMEX, ABENT
  <AAAA>-<inspeccion>/        año y tipo: 2026-anexo21
    Expediente/               lo que revisa la unidad de inspección
      <subcarpetas libres>/   se conserva la organización del cliente (cláusulas, meses)
    Minutas/                  reuniones, transcripciones, correos de acuerdos
NORMATIVA/
  <AAAA>-sat/
    Normativa/                normativa pública (RMF, anexos, guías, especificaciones del SAT)
```

- Una carpeta por cliente y una por inspección. Una inspección nueva del mismo cliente (otro año u
  otro tipo) es otra carpeta de segundo nivel, nunca se mezcla con la anterior.
- **Subcarpetas libres:** conserva la estructura que trae el cliente (por ejemplo las cláusulas del
  SGM: `5.4 Revision por la direccion`, `7. Confirmacion metrologica`). Quita acentos y caracteres
  raros; se permiten espacios, puntos y guiones. Los meses llevan número para que ordenen:
  `01 Enero`, `02 Febrero`.
- **Normativa pública** (RMF, anexos 21/22/23, guías y esquemas del SAT) va una sola vez en
  `NORMATIVA/`, no dentro de cada cliente. Lo que es del cliente (permisos, avisos, acuses) va en su
  `Expediente`.

## Nombres de archivo

`AAAA-MM-DD_descripcion_vN.ext`, todo en minúsculas: la regex no admite mayúsculas.

### Fecha, en este orden de prioridad

1. **La del documento** si viene en el nombre o el contenido: firma, publicación en el DOF, fecha
   de corte de un reporte (`PMX-04 Reporte ... 31-05-2026` → `2026-05-31`; `Anexo_21_RMF2026-13012026`
   → `2026-01-13`).
2. **El periodo** si el documento es de un mes: el último día del mes (`MedicionComercial abril 2026`
   → `2026-04-30`; `202601_Acuse_Recepcion` → `2026-01-31`; carpeta `Abril/` → `2026-04-30`).
3. **La fecha de integración al expediente:** la fecha de modificación del archivo local.

Nunca uses la fecha de hoy ni la de subida. En el plan, di de cuál de las tres salió cada fecha.

### Descripción

- Minúsculas, sin acentos, palabras separadas por guion. Corta, pero que se entienda sin abrir el
  archivo: máximo unas 8 palabras.
- **Códigos de documento al inicio, tal cual:** `SG-PC-03 Revision por la direccion Rev. 00` →
  `sg-pc-03-revision-por-la-direccion-rev00`. La revisión del documento (`Rev. 00`, `Rev01`, `r1`)
  forma parte de la descripción como `rev00`, `rev01`; no es la `_vN`.
- **Reportes del SAT** (`M_<uuid>_<RFC>_<RFC proveedor>_<fecha>_<clave>_..._JSON.zip`): tipo,
  RFC del contribuyente y los primeros 8 caracteres del UUID, que distinguen envíos del mismo mes:
  `2026-09-30_reporte-mensual-sat-tra950802h91-01eab5cb_v1.zip`. Los diarios (`D_...`) usan
  `reporte-diario-sat`.
- Quita ruido: `(1)`, `copia`, `vf`, `final`, `definitivo`, dobles espacios, el nombre del cliente
  si ya lo dice la carpeta.
- Corrige erratas evidentes (`ener0` → `enero`) y dilo en el plan.

### Versión

`_v1` la primera vez que se sube. Si el contenido cambia y la persona confirma que es el mismo
documento, `si_existe=nueva_version` y SharePoint guarda el historial. Si es otro documento con el
mismo nombre, usa `_v2`.

## Qué no se sube

- **Videos** (`mp4`, `mov`): se quedan en local; se sube la transcripción a `Minutas`.
- **Duplicados:** compara por hash (`sha256sum`) antes de planear. Si dos copias difieren pero el
  contenido es el mismo (archivo vuelto a guardar), sube la que coincide con el original (por
  ejemplo, con el `.zip` del que salió) y dilo.
- **Carpetas extraídas de un `.zip` que también se sube**: sube solo uno de los dos. Si los archivos
  se referencian por nombre (esquemas JSON/XSD), sube el `.zip` original para no romperlos al
  renombrar.
- Extensiones fuera de la lista de `convencion`: pregunta antes de pedir que se agreguen.

## Carpeta de trabajo

Los originales de la persona no se renombran. Copia cada archivo con su nombre nuevo a
`/home/javier/Documents/sharepoint-staging/<CLIENTE>/<inspeccion>/...`, con el mismo árbol que tendrá
en SharePoint, y planea desde ahí (`planear_subida` con origen en esa carpeta y destino
`<CLIENTE>/<inspeccion>`).

Sube también, en la raíz del `Expediente`, un índice `AAAA-MM-DD_indice-nombres-originales_v1.md`
con la tabla `nombre nuevo | ruta original | origen de la fecha`, para que el inspector encuentre
cualquier documento por su nombre de siempre.

## Casos

| Documento | Destino |
| --- | --- |
| Procedimiento del SGM con código | `Expediente/<cláusula>/2026-11-26_sg-pc-07-proveedores-rev00_v1.docx` |
| Certificado de calibración | `Expediente/7. Confirmacion metrologica/Certificados/.../2026-06-30_os-57236-fspr-ccpt-16766_v1.pdf` |
| Reporte mensual SAT (JSON zip) | `Expediente/Acuses SAT 2026/04 Abril/2026-04-30_reporte-mensual-sat-atx121128qm9-409982b6_v1.zip` |
| Acuse de recepción del SAT | `Expediente/Acuses SAT 2026/01 Enero/2026-01-31_acuse-recepcion_v1.pdf` |
| Transcripción de reunión | `Minutas/2026-11-26_transcripcion-reunion-0942_v1.txt` |
| Correo con acuerdos (`.msg`) | Si es de una reunión, `Minutas`; si es evidencia de un envío, junto al reporte del mes |
| Anexo 21 publicado en el DOF | `NORMATIVA/2026-sat/Normativa/02 Anexo 21/2026-01-13_anexo-21-rmf2026_v1.pdf` |
| Reporte de pentest | `Expediente/Pentest/2026-11-30_klipp-reporte-tecnico-v2_v1.pdf` |
