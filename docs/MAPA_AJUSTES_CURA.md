# Mapa de ajustes de Cura por nivel

**Basic** reúne 10 controles habituales. **Advanced** añade 48 controles de proceso y material. **Expert** añade el resto y permite consultar las 693 filas del panel. Los niveles son acumulativos. Cambiar de nivel conserva el perfil, las ediciones y el laminado.

La pestaña **All** reúne las categorías del nivel elegido. La búsqueda funciona en todas las categorías de ese nivel. Para encontrar un parámetro calculado, elige **Expert** y busca su nombre o su identificador.

Consulta el [CSV con los 710 ajustes de Cura](MAPA_AJUSTES_CURA.csv) para filtrar por categoría, nivel mínimo o disponibilidad y revisar las fórmulas y dependencias de cada ajuste. Incluye las 693 filas del panel y los 17 identificadores internos del extrusor.

## Controles de Basic y Advanced

La columna de Advanced incluye solo los controles adicionales. Se usan los nombres del panel. Los ajustes sin aplicación en el contexto actual se ocultan en estos dos niveles.

| Categoría de Cura | Pestaña | Basic | Añadidos en Advanced |
|---|---|---|---|
| Calidad | Quality | Layer Height | Initial Layer Height |
| Paredes | Quality · Strength | Wall Thickness | Optimize Wall Printing Order, Wall Ordering, Horizontal Expansion, Hole Horizontal Expansion, Z Seam Alignment, Z Seam Position, Seam Corner Preference |
| Techos y suelos | Strength | Top/Bottom Thickness | Top/Bottom Pattern, Monotonic Top/Bottom Order, Enable Ironing, Iron Only Highest Layer |
| Relleno | Strength | Infill Density | Infill Line Multiplier, Gradual Infill Steps, Infill Before Walls |
| Velocidad | Speed | Print Speed | Travel Speed, Enable Acceleration Control, Print Acceleration, Enable Jerk Control, Print Jerk |
| Desplazamiento | Speed | — | Enable Retraction, Retract at Layer Change, Retraction Distance, Retraction Speed, Avoid Printed Parts When Traveling, Z Hop When Retracted, Z Hop Height |
| Ventilación | Speed | — | Enable Print Cooling, Fan Speed, Minimum Layer Time |
| Soportes | Support | Generate Support, Support Density | Support Structure, Support Placement, Support Overhang Angle, Support Pattern, Enable Support Brim, Support Z Distance, Support X/Y Distance, Enable Support Interface, Support Interface Thickness, Support Interface Density, Support Interface Pattern |
| Adhesión | Support | Build Plate Adhesion Type | Skirt Line Count, Skirt Distance, Brim Width, Brim Distance, Raft Extra Margin, Raft Air Gap |
| Material | Material | Printing Temperature, Build Plate Temperature | Flow |

## Cómo se separan los controles de los resultados

- **Grosor y relleno.** Basic ofrece el grosor de pared y de las superficies, y la densidad de relleno. Expert muestra el número de líneas, los recuentos de capas y la distancia de relleno que calcula Cura.
- **Soportes.** Activa **Generate Support** en Basic para ver **Support Density**. Advanced permite elegir la estructura, el patrón y la interfaz. En Expert se pueden consultar o fijar **Support Line Distance** y la distancia de primera capa. Si la distancia ya estaba fijada, pulsa **↺** hasta recuperar **Auto**.
- **Velocidad y temperatura.** Se mantienen los controles principales. Los valores específicos de paredes, rellenos, soportes y temperaturas de primera capa se reservan para Expert.
- **Valores iniciales según el contexto.** Cura propone una densidad según el tipo de soporte y un grosor según el modo espiral. Ambos siguen siendo controles principales. Cambiar un valor a Manual o guardar un perfil no rebaja el nivel de un parámetro derivado.

## Cobertura completa

Las cifras son acumulativas. Las filas de Expert marcadas como **Inactive** se pueden consultar. Para editarlas hay que cumplir su condición de Cura. Las marcadas como **Fixed** corresponden a restricciones de la impresora. Hay además 17 identificadores internos del extrusor sin fila de edición.

| Categoría de Cura | Basic | Advanced | Expert | Solo en Expert | Internos |
|---|---:|---:|---:|---:|---:|
| Calidad | 1 | 2 | 15 | 13 | 0 |
| Paredes | 1 | 8 | 32 | 24 | 0 |
| Techos y suelos | 1 | 5 | 48 | 43 | 0 |
| Relleno | 1 | 4 | 30 | 26 | 0 |
| Velocidad | 1 | 6 | 76 | 70 | 0 |
| Desplazamiento | 0 | 7 | 24 | 17 | 0 |
| Ventilación | 0 | 3 | 15 | 12 | 0 |
| Soportes | 2 | 13 | 87 | 74 | 0 |
| Adhesión | 1 | 7 | 78 | 71 | 0 |
| Material | 2 | 3 | 60 | 57 | 0 |
| Máquina | 0 | 0 | 68 | 68 | 17 |
| Doble extrusión | 0 | 0 | 28 | 28 | 0 |
| Reparación de malla | 0 | 0 | 16 | 16 | 0 |
| Modos especiales | 0 | 0 | 15 | 15 | 0 |
| Experimental | 0 | 0 | 89 | 89 | 0 |
| Posprocesado | 0 | 0 | 7 | 7 | 0 |
| Línea de comandos | 0 | 0 | 5 | 5 | 0 |
| **Total** | **10** | **58** | **693** | **635** | **17** |

El [selector de niveles](../overlays/mosaic/src/gui/ad4-presets.mjs) contiene las dos listas de controles directos. Los nuevos parámetros de Cura entran en Expert por defecto. Los filtros de presentación son independientes de las reglas de cálculo, la validación y la exportación a CuraEngine.
