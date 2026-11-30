# eco_cuantitativa.py — ecointensidad por ROI

## 1. Prepara la carpeta

Pon en una sola carpeta cada imagen junto con su ROI:

```
ecografias/
  eco_cuantitativa.py
  imagenes/
    P001_RF_ND_1.png
    P001_RF_ND_1.roi          ← ROI de ImageJ/Fiji (Ctrl+Shift+E… o ROI Manager → More → Save)
    P001_RF_ND_2.png
    P001_RF_ND_2_mask.png     ← o una máscara: ROI blanco sobre fondo negro, mismo tamaño
    P001_BB_D_1.dcm
    P001_BB_D_1.roi
```

Nombre recomendado: `<ID>_<músculo>_<lado>_<repetición>`, por ejemplo `P001_RF_ND_1`. Con esa convención, el Excel trae una hoja **Resumen** que promedia las 3 repeticiones por paciente, músculo y lado, y muestra el CV entre repeticiones.

## 2. Instala las dependencias (una sola vez)

```
pip install numpy pillow pandas openpyxl roifile pydicom
```

Solo si vas a usar `--pyradiomics`:

```
pip install pyradiomics SimpleITK
# si falla al compilar (Python 3.12 o superior):
pip install pyradiomics-bhklab SimpleITK
```

## 3. Ejecuta

```
python eco_cuantitativa.py imagenes                 # media, mediana, P10, P90, DE, CV…
python eco_cuantitativa.py imagenes --qc            # además guarda imagenes/qc/ con el contorno del ROI
python eco_cuantitativa.py imagenes --pyradiomics   # además las 93 características (bin width 10)
```

El resultado queda en `imagenes/ecointensidad.xlsx`, con las hojas *Resumen* y *Por imagen*.

## Prompt sugerido para Claude Code

> En la carpeta `imagenes/` tengo ecografías musculares con sus ROI. Instala lo necesario y corre `python eco_cuantitativa.py imagenes --qc`. Revisa las imágenes de `qc/` para confirmar que los ROI excluyen fascia y hueso, y luego resúmeme el P10 y la media por músculo y lado.

## Antes de comparar valores

- Usa el mismo equipo, transductor, ganancia, profundidad, foco y preajuste. Si cambia cualquiera de ellos, los grises no son comparables.
- Exporta la imagen sin compresión fuerte (PNG o DICOM mejor que JPG) y sin texto, caliper ni escalas dentro del ROI.
- Las capturas RGB se convierten a gris con la ponderación de luminancia. Si el equipo aplica un mapa de color o un post-procesado distinto, los valores cambian.
