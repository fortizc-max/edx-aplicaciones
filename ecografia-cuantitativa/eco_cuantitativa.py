#!/usr/bin/env python3
"""
eco_cuantitativa.py — Ecointensidad cuantitativa de ecografía muscular por ROI.

Calcula, para cada imagen con su ROI:
    área del ROI (px), media, DE, mediana, P10, P25, P75, P90, mín, máx,
    coeficiente de variación (DE/media) y asimetría.
Opcional (--pyradiomics): las ~93 características de PyRadiomics
(primer orden + GLCM, GLRLM, GLSZM, GLDM, NGTDM) con bin width 10,
igual que Le Calvé et al., Muscle & Nerve 2026.

ESTRUCTURA DE ARCHIVOS (una carpeta):
    P001_RF_ND_1.png        imagen ecográfica (png, jpg, tif, bmp o dcm)
    P001_RF_ND_1_mask.png   máscara: ROI en blanco, resto en negro
       — o bien —
    P001_RF_ND_1.roi        ROI exportado desde ImageJ/Fiji (polígono, freehand, rectángulo u óvalo)

CONVENCIÓN DE NOMBRE (recomendada, no obligatoria):
    <ID>_<musculo>_<lado>_<repeticion>
    lado: D (dominante) / ND (no dominante), o DER / IZQ
    Si el nombre la sigue, la tabla incluye un resumen promediando las repeticiones.

USO:
    python eco_cuantitativa.py CARPETA_IMAGENES
    python eco_cuantitativa.py CARPETA_IMAGENES --salida resultados.xlsx
    python eco_cuantitativa.py CARPETA_IMAGENES --pyradiomics
    python eco_cuantitativa.py CARPETA_IMAGENES --qc          (guarda PNG con el ROI superpuesto)

DEPENDENCIAS:
    pip install numpy pillow pandas openpyxl
    pip install roifile          (solo si usas .roi de ImageJ)
    pip install pydicom          (solo si usas .dcm)
    pip install pyradiomics SimpleITK   (solo con --pyradiomics)
        Si "pip install pyradiomics" falla al compilar (pasa con Python 3.12+),
        usa la versión mantenida:  pip install pyradiomics-bhklab SimpleITK

ADVERTENCIA: la ecointensidad solo es comparable entre imágenes adquiridas
con el mismo equipo, transductor, ganancia, profundidad y preajuste. Las capturas
de pantalla con texto, escalas o marcadores dentro del ROI alteran los valores.
"""

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

EXT_IMG = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".dcm"}
PATRON = re.compile(r"^(?P<id>[^_]+)_(?P<musculo>[^_]+)_(?P<lado>[^_]+)(?:_(?P<rep>\d+))?$")


# --------------------------------------------------------------------------- lectura
def leer_imagen(ruta: Path) -> np.ndarray:
    """Devuelve la imagen en escala de grises 0-255 (float)."""
    if ruta.suffix.lower() == ".dcm":
        try:
            import pydicom
        except ImportError:
            sys.exit("Para leer DICOM instala pydicom:  pip install pydicom")
        ds = pydicom.dcmread(str(ruta))
        arr = ds.pixel_array.astype(float)
        if arr.ndim == 3 and arr.shape[-1] in (3, 4):  # ecógrafos suelen guardar RGB
            arr = arr[..., :3] @ np.array([0.299, 0.587, 0.114])
        elif arr.ndim == 3:  # multiframe: primer cuadro
            arr = arr[0]
        if arr.max() > 255:
            arr = arr / arr.max() * 255
        return arr
    img = Image.open(ruta)
    if img.mode in ("I;16", "I;16B", "I"):
        arr = np.asarray(img, dtype=float)
        return arr / arr.max() * 255 if arr.max() > 255 else arr
    return np.asarray(img.convert("L"), dtype=float)


def mascara_desde_png(ruta: Path, forma) -> np.ndarray:
    m = np.asarray(Image.open(ruta).convert("L")) > 127
    if m.shape != forma:
        raise ValueError(f"la máscara {ruta.name} mide {m.shape} y la imagen {forma}")
    return m


def mascara_desde_roi(ruta: Path, forma) -> np.ndarray:
    try:
        import roifile
    except ImportError:
        sys.exit("Para leer .roi de ImageJ instala roifile:  pip install roifile")
    rois = roifile.roiread(str(ruta))
    if not isinstance(rois, list):
        rois = [rois]
    lienzo = Image.new("L", (forma[1], forma[0]), 0)
    dib = ImageDraw.Draw(lienzo)
    for r in rois:
        tipo = r.roitype
        if tipo == roifile.ROI_TYPE.RECT:
            dib.rectangle([r.left, r.top, r.right - 1, r.bottom - 1], fill=255)
        elif tipo == roifile.ROI_TYPE.OVAL:
            dib.ellipse([r.left, r.top, r.right - 1, r.bottom - 1], fill=255)
        else:
            pts = r.coordinates()
            if pts is None or len(pts) < 3:
                raise ValueError(f"{ruta.name}: ROI sin área (¿es una línea o un punto?)")
            dib.polygon([tuple(p) for p in pts], fill=255)
    return np.asarray(lienzo) > 0


def buscar_mascara(img: Path):
    base = img.with_suffix("")
    for cand in (
        Path(f"{base}_mask.png"), Path(f"{base}_mask.tif"), Path(f"{base}_mascara.png"),
        Path(f"{base}.roi"),
    ):
        if cand.exists():
            return cand
    return None


# --------------------------------------------------------------------------- cálculo
def estadisticas(vals: np.ndarray) -> dict:
    media = vals.mean()
    de = vals.std(ddof=1) if vals.size > 1 else 0.0
    asim = (((vals - media) / de) ** 3).mean() if de > 0 else 0.0
    p = np.percentile(vals, [10, 25, 50, 75, 90])
    return {
        "area_px": int(vals.size),
        "media": media, "de": de, "mediana": p[2],
        "p10": p[0], "p25": p[1], "p75": p[3], "p90": p[4],
        "minimo": vals.min(), "maximo": vals.max(),
        "cv": de / media if media > 0 else np.nan,
        "asimetria": asim,
    }


def pyradiomics_features(gris: np.ndarray, mascara: np.ndarray, bin_width: float) -> dict:
    try:
        import SimpleITK as sitk
        from radiomics import featureextractor, logger
    except ImportError:
        sys.exit("Para --pyradiomics instala:  pip install pyradiomics SimpleITK\n"
                 "(si falla con Python 3.12+:  pip install pyradiomics-bhklab SimpleITK)")
    import logging
    logger.setLevel(logging.ERROR)
    ext = featureextractor.RadiomicsFeatureExtractor(binWidth=bin_width, force2D=True)
    ext.disableAllFeatures()
    for clase in ("firstorder", "glcm", "glrlm", "glszm", "gldm", "ngtdm"):
        ext.enableFeatureClassByName(clase)
    im = sitk.GetImageFromArray(gris.astype(np.float32))
    mk = sitk.GetImageFromArray(mascara.astype(np.uint8))
    res = ext.execute(im, mk, label=1)
    return {f"rad_{k.replace('original_', '')}": float(v)
            for k, v in res.items() if k.startswith("original_")}


def guardar_qc(gris, mascara, destino: Path):
    base = Image.fromarray(gris.clip(0, 255).astype(np.uint8)).convert("RGB")
    m = mascara
    for _ in range(2):  # contorno de 2 px de grosor
        p = np.pad(m, 1)
        m = m & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    borde = mascara & ~m
    arr = np.asarray(base).copy()
    arr[borde] = [255, 220, 0]
    Image.fromarray(arr).save(destino)


# --------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description="Ecointensidad cuantitativa por ROI.")
    ap.add_argument("carpeta", type=Path)
    ap.add_argument("--salida", type=Path, default=None,
                    help="archivo .xlsx o .csv (por defecto: ecointensidad.xlsx en la carpeta)")
    ap.add_argument("--pyradiomics", action="store_true",
                    help="añade las características de PyRadiomics")
    ap.add_argument("--bin-width", type=float, default=10,
                    help="ancho de bin para PyRadiomics (por defecto 10, como Le Calvé 2026)")
    ap.add_argument("--qc", action="store_true",
                    help="guarda imágenes de control con el contorno del ROI en carpeta qc/")
    a = ap.parse_args()

    if not a.carpeta.is_dir():
        sys.exit(f"No existe la carpeta {a.carpeta}")
    imagenes = sorted(
        p for p in a.carpeta.iterdir()
        if p.suffix.lower() in EXT_IMG and not re.search(r"_(mask|mascara)$", p.stem)
    )
    if not imagenes:
        sys.exit("No encontré imágenes en la carpeta.")
    if a.qc:
        (a.carpeta / "qc").mkdir(exist_ok=True)

    filas, sin_roi = [], []
    for img in imagenes:
        m_ruta = buscar_mascara(img)
        if m_ruta is None:
            sin_roi.append(img.name)
            continue
        try:
            gris = leer_imagen(img)
            mascara = (mascara_desde_roi if m_ruta.suffix == ".roi" else mascara_desde_png)(
                m_ruta, gris.shape)
        except ValueError as e:
            print(f"  ✗ {img.name}: {e}")
            continue
        if mascara.sum() < 50:
            print(f"  ✗ {img.name}: ROI de {mascara.sum()} px, demasiado pequeño")
            continue

        fila = {"archivo": img.name, "roi": m_ruta.name}
        mt = PATRON.match(img.stem)
        if mt:
            fila.update({"id": mt["id"], "musculo": mt["musculo"],
                         "lado": mt["lado"], "repeticion": mt["rep"]})
        fila.update(estadisticas(gris[mascara]))
        if a.pyradiomics:
            fila.update(pyradiomics_features(gris, mascara, a.bin_width))
        if a.qc:
            guardar_qc(gris, mascara, a.carpeta / "qc" / f"{img.stem}_qc.png")
        filas.append(fila)
        print(f"  ✓ {img.name}: media {fila['media']:.1f}  P10 {fila['p10']:.1f}  "
              f"({fila['area_px']} px)")

    if not filas:
        sys.exit("Ninguna imagen tenía ROI válido.")
    df = pd.DataFrame(filas)
    num = df.select_dtypes("number").columns
    df[num] = df[num].round(3)

    resumen = None
    if {"id", "musculo", "lado"} <= set(df.columns) and df["id"].notna().all():
        cols = ["media", "mediana", "p10", "p90", "de", "cv"]
        g = df.groupby(["id", "musculo", "lado"])
        resumen = g[cols].mean().round(2)
        resumen.insert(0, "n_imagenes", g.size())
        # variabilidad entre repeticiones (CV de la media entre las imágenes)
        resumen["cv_entre_reps_%"] = (g["media"].std() / g["media"].mean() * 100).round(1)
        resumen = resumen.reset_index()

    salida = a.salida or a.carpeta / "ecointensidad.xlsx"
    if salida.suffix.lower() == ".csv":
        df.to_csv(salida, index=False)
        if resumen is not None:
            resumen.to_csv(salida.with_name(salida.stem + "_resumen.csv"), index=False)
    else:
        with pd.ExcelWriter(salida) as xw:
            if resumen is not None:
                resumen.to_excel(xw, sheet_name="Resumen", index=False)
            df.to_excel(xw, sheet_name="Por imagen", index=False)

    print(f"\n{len(filas)} imágenes procesadas → {salida}")
    if sin_roi:
        print(f"{len(sin_roi)} sin ROI (omitidas): {', '.join(sin_roi[:10])}"
              + (" …" if len(sin_roi) > 10 else ""))


if __name__ == "__main__":
    main()
