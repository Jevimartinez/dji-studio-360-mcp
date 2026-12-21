"""Localized text visible in Studio. The public API always uses English keys."""
import unicodedata

COPY_SUFFIX = "-副本"

LABELS = {
    "filter": ("Filter", "Filtro"),
    "filter strength": ("Strength", "Intensity", "Intensidad"),
    "effects": ("Effects", "Efectos"),
    "effect basic": ("Basic", "Básico"),
    "effect split": ("Split", "Dividir"),
    "effect light": ("Light", "Luz"),
    "effect retro": ("Retro",),
    "copy properties": ("Copy properties", "Copiar propiedades"),
    "paste properties": ("Paste properties", "Pegar propiedades"),
    "replace": ("Replace", "Sustituir"),
    "keep video effects": ("Apply original video effects", "Aplicar efectos de vídeo originales"),
    "replace clip": ("Replace clip", "Sustituir clip"),
    "delete clip": ("Delete clip", "Eliminar clip"),
    "entire timeline": ("Entire timeline", "Full timeline", "Cronología completa"),
    "single clip": ("Single clip", "One single clip", "Un único clip"),
    "individual clips": ("Multiple individual clips", "Multiple separate clips", "Varios clips individuales"),
    "export speed": ("Speed priority", "Prioritize speed", "Prioridad de velocidad"),
    "export quality": ("Quality priority", "Prioritize quality", "Prioridad de calidad"),
    "export bottom_right": ("Bottom right", "Lower right corner", "Esquina inferior derecha"),
    "export top_right": ("Top right", "Upper right corner", "Esquina superior derecha"),
    "export bottom_left": ("Bottom left", "Lower left corner", "Esquina inferior izquierda"),
    "export top_left": ("Top left", "Upper left corner", "Esquina superior izquierda"),
    "export bottom": ("Bottom", "Inferior"),
    "export top": ("Top", "Superior"),
    "library all": ("All items", "All", "Todos los elementos"),
    "library video": ("Videos", "Vídeos"),
    "library images": ("Images", "Imágenes"),
    "library favorites": ("Favorites", "Favoritos"),
    "library imported": ("Import time", "Date imported", "Hora de importación"),
    "library created": ("Creation time", "Date created", "Hora de creación"),
    "library modified": ("Edit time", "Modified time", "Hora de edición"),
    "library type": ("File type", "Tipo de archivo"),
    "library size": ("File size", "Tamaño del archivo"),
    "library name": ("File name", "Nombre de archivo"),
    "library ascending": ("Ascending", "Ascendente"),
    "library descending": ("Descending", "Descendente"),
    "show folder": ("Open in folder", "Show in folder", "Abrir en carpeta"),
    "remove from list": ("Remove from list", "Eliminar de la lista"),
    "favorite": ("Favorites", "Add to favorites", "Favoritos"),
    "unfavorite": ("Remove from favorites", "Quitar de favoritos"),
    "watermark": ("Watermark", "Filigrana"),
    "export selected clips": ("Export selected clips", "Exportar clips seleccionados"),
    "show in media": ("Show in media album", "Mostrar en el Álbum multimedia"),
    "extract audio": ("Extract audio", "Extraer el audio", "Extraer audio"),
    "select all": ("Select all", "Seleccionar todo"),
    "paste": ("Paste", "Pegar"),
    "guide master": ("Enable composition guides", "Habilitar guías de composición"),
    "guide grid": ("Grid", "Cuadrícula"),
    "guide center": ("Center point", "Punto central"),
    "guide cross": ("Cross lines", "Crosshairs", "Líneas cruzadas"),
    "guide diagonals": ("Diagonals", "Diagonales"),
    "camera view": ("Camera View", "Vista de cámara"),
    "direction lock": ("Direction Lock", "Direction Locked", "Bloqueo de dirección"),
    "reduction off": ("Off", "Disabled", "Desactivado"),
    "reduction default": ("Default", "Predeterminado"),
    "reduction high": ("High", "Alto"),
    "curves": ("Curves", "Curvas"),
    "grading primary": ("Primary", "Principal"),
    "grading log": ("Log", "Registro"),
    "wheels": ("Color grading", "Color wheels", "Gradación de color"),
    "basic correction": ("Basic correction", "Basic adjustments", "Corrección básica"),
    "text settings": ("Text settings", "Configuración de texto"),
    "audio": ("Audio",),
    "music recommended": ("Recommended", "Recomendado"),
    "music travel": ("Travel", "Viajes"),
    "music vlog": ("Vlog", "Videoblog"),
    "music romantic": ("Romantic", "Romántico"),
    "music happy": ("Happy", "Alegre"),
    "music tempo": ("Tempo", "Beat"),
    "music cute": ("Cute", "Bonitos"),
    "music relaxed": ("Relaxed", "Relaxing", "Relajado"),
    "music dji": ("DJI",),
    "music style": ("Style", "Estilo"),
    "music nature": ("Nature", "Naturaleza"),
    "music voice": ("Voice", "Voz"),
    "music animal": ("Animal", "Animals"),
    "music transition": ("Transition", "Transición"),
    "music variety": ("Variety show", "Show de variedades"),
    "volume": ("Volume", "Volumen"),
    "fade_in": ("Fade in", "Fundido de entrada"),
    "fade_out": ("Fade out", "Fundido de salida"),
    "default text": ("Default text", "Texto predeterminado"),
    "basic transitions": ("Basic", "Básico"),
    "transitions": ("Transitions", "Transiciones"),
    "duration": ("Duration", "Duración"),
    "apply all": ("Apply to all", "Aplicar a todos", "Aplicar a todo"),
    "free view": ("Free View", "Vista libre", "\u81ea\u7531\u89c6\u89d2"),
    "constant speed": ("Constant speed", "Uniform speed", "Velocidad constante", "\u5e38\u89c4\u53d8\u901f"),
    "import": ("Import", "Importar", "\u5bfc\u5165"),
    "open": ("Open", "Abrir", "\u6253\u5f00"),
    "image": ("Image", "Imagen"),
    "adjust": ("Adjust", "Adjustment", "Ajustar"),
    "beauty": ("Beauty", "Beautify", "Belleza"),
    "speed": ("Speed", "Velocidad"),
    "variable speed": ("Variable speed", "Curve speed", "Velocidad variable"),
    "none": ("None", "Ninguno"),
    "custom": ("Custom", "Personal...", "Personalizado"),
    "montage": ("Montage", "Montaje"),
    "hero_moment": ("Hero moment", "Hero mo...", "Moment...", "Momento"),
    "bullet_time": ("Bullet time", "Bullet...", "Tiempo..."),
    "jump": ("Jump", "Saltar"),
    "fast_in": ("Fast in", "Entrada..."),
    "fast_out": ("Fast out", "Salida rá..."),
    "menu": ("Menu", "Men\u00fa"),
    "preferences": ("Preferences", "Preferencias"),
    "settings advanced": ("Advanced", "Avanzada"),
    "settings paths": ("Draft storage location", "Ubicación de almacenamiento de los borradores"),
    "settings cache": ("Resource cache", "Caché de recursos"),
    "settings media": ("Automatic Log color recovery", "Recuperación automática de color Log"),
    "settings codecs": ("Codec settings", "Configuración de códecs"),
    "settings environment": ("Environment check", "Comprobación del entorno"),
    "global": ("Global settings", "Configuraci\u00f3n global"),
    "project": ("Project settings", "Configuraci\u00f3n del proyecto"),
    "shortcuts": ("Keyboard shortcuts", "Atajos de teclado"),
    "remove smart": ("Delete Smart Tracking", "Remove Smart Tracking", "Eliminar seguimiento inteligente"),
    "still": ("Images", "Image", "Imágenes"),
    "pano still": ("Panoramic image", "Panoramic images", "Imagen panorámica"),
    "change folder": ("Change", "Cambiar"),
    "select folder": ("Select Folder", "Choose Folder", "Seleccionar carpeta"),
    "confirm still": ("Confirm", "Confirmar"),
    "cancel still": ("Cancel", "Cancelar"),
    "smart": ("Smart Tracking", "Intelligent Tracking", "Seguimiento inteligente", "智能跟随", "智能跟踪"),
    "select": ("Select a target to track in the camera view", "Select a subject to track in the camera view",
               "Seleccionar un objetivo a seguir en la vista de cámara", "在画面中框选跟随目标"),
    "start": ("Start", "Start tracking", "Start tr...", "Iniciar se...", "Iniciar seguimiento", "开始跟随", "开始跟踪"),
    "home": ("Recent projects", "Recent drafts", "Proyectos recientes", "最近项目"),
    "duplicate": ("Duplicate", "Duplicate project", "Copy draft", "Copy project", "Copiar borrador", "复制草稿"),
    "rename": ("Rename", "Renombrar", "重命名"),
    "video": ("Video", "Videos", "Vídeos", "视频"),
    "panorama": ("Panoramic video", "Panorama video", "360° video", "Vídeo panorámico", "全景视频"),
    "resolution": ("Resolution", "Resolución", "分辨率"),
    "frame rate": ("Frame rate", "Tasa de fotog...", "Tasa de fotogramas", "帧率"),
    "bitrate": ("Bitrate", "Bit rate", "Tasa de bits", "码率"),
    "low": ("Low", "Lower", "Baja", "Más baja", "较低"),
    "recommended": ("Recommended", "Recomendada", "推荐"),
}


def key(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


def matches(label, text):
    return key(text) in {key(x) for x in LABELS.get(label, (label,))}


def option_matches(want, actual):
    # A resolution may be followed by the pixel dimensions.
    return matches(want.lower(), actual.split("-")[0]) or key(want) == key(actual)


def row_center(lines, box, scale, label):
    """Match one or two lines in the label column. Spanish wraps at 100% DPI."""
    left, top, _, bottom = box
    column = sorted(((r[1], r[3], text) for text, r in lines
                     if r[0] < left + 135 * scale and top <= r[1] and r[3] < bottom - 30 * scale))
    for i, (y, end, text) in enumerate(column):
        if matches(label, text):
            return (y + end) // 2
        if i + 1 < len(column):
            y2, end2, part = column[i + 1]
            if y2 - end < 24 * scale and matches(label, text + part):
                return (y + end2) // 2
    return None
