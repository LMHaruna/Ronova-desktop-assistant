"""Figma 60:2 assets and geometry, rendered independently of service state."""
from pathlib import Path
from functools import cached_property
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from client_fonts import scaled_size
from client_theme import COLORS

# User-approved revision: a solid black body and a six-pixel screen bezel.
PHONE_BODY = (800,79,340,709)
PHONE_BODY_RADIUS = 50
PHONE_SCREEN = (806,85,328,697)
PHONE_SCREEN_RADIUS = 44
CHAT_PANEL = PHONE_SCREEN
CHAT_PANEL_RADIUS = PHONE_SCREEN_RADIUS


def phone_clock():
    return datetime.now(timezone(timedelta(hours=8))).strftime('%H:%M')

# Original SVG assets are retained. The scene is scaled as one unit.
SLOTS = {
 'imgCallIdleBlurV10':(0,0,1280,802), 'imgVector':(0,0,1280,64),
 'imgVector1':(1160,12,86,40), 'imgVector2':(1175.1,23.1,17.8,17.8),
 'imgVector3':(1181.44,29.43,5.19995,5.2), 'imgVector4':(0,64,1280,738),
 'imgVector5':(710,87,520,520),
 'imgVector8':(814,93,312,681),
 'imgVector9':(785,127,370,370), 'imgVector10':(918,93,104,25),
 'imgVector11':(1009.15,103.22,5.59998,5.60001),


 'imgVector16':(871.04,194.97,198,198), 'imgVector17':(882.05,206.03,176,176),
 'imgVector18':(881.05,205.03,178,178), 'imgVector19':(878.98,478,182,61),



 'imgVector27':(927,763,86,4),
}


def pil_pixmap(image):
    image = image.convert('RGBA')
    raw = image.tobytes()
    return QPixmap.fromImage(QImage(raw,image.width,image.height,image.width*4,
                                   QImage.Format.Format_RGBA8888).copy())


def paint_call_control(painter, key, x, amount, muted=False, *, video=False, enabled=True):
    """One 24px rounded-stroke icon family, drawn at the current scene scale."""
    painter.save(); painter.translate(x+30,690+2.5*amount)
    painter.scale(1-.11*amount,1-.11*amount)
    painter.setPen(Qt.PenStyle.NoPen)
    background = '#37AA7A' if key=='answer' else '#CB3D54' if key=='end' else COLORS['elevated']
    if not enabled: painter.setOpacity(.38)
    glass = QColor(background); glass.setAlpha(235 if key in ('answer','end') else 195)
    if video and key not in ('answer','end'): glass = QColor(34,35,40,150)
    painter.setBrush(glass)
    painter.setPen(QPen(QColor(255,255,255,35) if video else QColor(COLORS['border']),.8))
    painter.drawEllipse(QRectF(-26,-26,52,52))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    ink = '#FFFFFF' if video or key in ('answer','end') else COLORS['text']
    painter.setPen(QPen(QColor(ink),1.9,Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    if key=='voice':
        painter.drawRoundedRect(QRectF(-4,-12,8,15),4,4)
        painter.drawArc(QRectF(-8,-6,16,15),180*16,180*16)
        painter.drawLine(QPointF(0,9),QPointF(0,13))
        painter.drawLine(QPointF(-4,13),QPointF(4,13))
        if muted:
            painter.setPen(QPen(QColor(background),5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-11,-11),QPointF(11,11))
            painter.setPen(QPen(QColor(ink),1.9,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-11,-11),QPointF(11,11))
    elif key in ('end','answer'):
        if key=='answer': painter.rotate(-125)
        path=QPainterPath(); path.moveTo(-13,0)
        path.cubicTo(-6,-7,6,-7,13,0); path.lineTo(12,5)
        path.quadTo(11,6,10,5); path.lineTo(6,3); path.lineTo(6,-1)
        path.quadTo(0,-3,-6,-1); path.lineTo(-6,3); path.lineTo(-10,5)
        path.quadTo(-11,6,-12,5); path.closeSubpath(); painter.drawPath(path)
    elif key=='speaker':
        path=QPainterPath(); path.moveTo(-10,-4); path.lineTo(-5,-4); path.lineTo(1,-9)
        path.lineTo(1,9); path.lineTo(-5,4); path.lineTo(-10,4); path.closeSubpath()
        painter.drawPath(path)
        if muted:
            painter.drawLine(QPointF(5,-3),QPointF(10,3))
            painter.drawLine(QPointF(10,-3),QPointF(5,3))
        else:
            painter.drawArc(QRectF(-3,-6,11,12),-55*16,110*16)
            painter.drawArc(QRectF(-5,-10,17,20),-54*16,108*16)
    elif key=='later':
        painter.drawEllipse(QRectF(-12,-12,24,24))
        painter.drawLine(QPointF(0,-7),QPointF(0,1)); painter.drawLine(QPointF(0,1),QPointF(6,4))
    else:
        path=QPainterPath(); path.moveTo(-8,-9); path.lineTo(8,-9)
        path.quadTo(12,-9,12,-5); path.lineTo(12,4); path.quadTo(12,8,8,8)
        path.lineTo(-2,8); path.lineTo(-8,12); path.lineTo(-8,8)
        path.quadTo(-12,8,-12,4); path.lineTo(-12,-5); path.quadTo(-12,-9,-8,-9)
        painter.drawPath(path)
        painter.drawLine(QPointF(-6,-2),QPointF(6,-2))
        painter.drawLine(QPointF(-6,3),QPointF(2,3))
    painter.restore()


class SceneAssetError(RuntimeError):
    """Asset failures that can safely identify the file in a startup dialog."""


class SceneAssets:
    def __init__(self, root):
        self.path = Path(root)/'design/client-assets'
        self.manifest = json.loads((self.path/'manifest.json').read_text(encoding='utf-8'))
        self.svgs = {}
        for asset in self.manifest['assets']:
            path = self.path/asset['file']
            if not path.is_file() or path.stat().st_size == 0 or hashlib.sha256(path.read_bytes()).hexdigest()!=asset['sha256']:
                raise SceneAssetError('界面素材缺失或校验失败：'+asset['file'])
            if asset['file'].endswith('.svg'):
                renderer = QSvgRenderer(str(path))
                if not renderer.isValid(): raise SceneAssetError('界面矢量素材无法读取：'+asset['file'])
                self.svgs[asset['name']] = renderer
        files={asset['name']:asset['file'] for asset in self.manifest['assets']}
        self._avatar_image = Image.open(self.path/files['imgAvatarRonovaOfficial']).convert('RGBA')
        self.avatar = pil_pixmap(self._avatar_image)
        self._avatar_sizes = {}
        self.geometries = {**SLOTS,
                           'imgAvatarRonovaOfficial':(898,222,144,144),
                           'phone_body':PHONE_BODY,'phone_screen':PHONE_SCREEN,
                           'phone_bezel':{'width':6,'color':'#040506'}}

    def avatar_pixmap(self, pixel_size):
        """Downsample once from the original at the actual painted resolution."""
        size=min(self._avatar_image.width,max(1,math.ceil(pixel_size)))
        if size not in self._avatar_sizes:
            if len(self._avatar_sizes)>=32:
                self._avatar_sizes.pop(next(iter(self._avatar_sizes)))
            self._avatar_sizes[size]=pil_pixmap(self._avatar_image.resize((size,size),Image.Resampling.LANCZOS))
        return self._avatar_sizes[size]

    def svg(self,painter,name,position=None):
        self.svgs[name].render(painter,QRectF(*(position or SLOTS[name])))

    def paint_phone_header(self,painter,light=False):
        """The same camera, clock, signal and battery geometry on every page."""
        painter.save()
        for name in ('imgVector10','imgVector11'): self.svg(painter,name)
        color=QColor('#252B35' if light else '#F5F5F7')
        painter.setBrush(Qt.BrushStyle.NoBrush); painter.setPen(QPen(color,1.4))
        painter.drawRoundedRect(QRectF(1093,104,24,12),3,3)
        painter.fillRect(QRectF(1096,107,16,6),color)
        painter.drawLine(1119,108,1119,112)
        painter.drawArc(QRectF(1068,104,18,12),35*16,110*16)
        painter.drawArc(QRectF(1072,108,10,8),35*16,110*16)
        painter.drawPoint(QPointF(1077,115))
        font=QFont(); font.setPixelSize(scaled_size(13)); painter.setFont(font)
        painter.drawText(QRectF(835,103,70,22),phone_clock())
        painter.restore()

    def paint(self,painter,motion=None,feedback=None,muted=False):
        self.paint_static(painter)
        self.paint_dynamic(painter,motion,feedback,muted)
        self.paint_phone_header(painter)

    def paint_static(self,painter,phone=True,*,companion=False):
        """Draw the static background and phone."""
        if not companion:
            self.svg(painter,'imgCallIdleBlurV10')
            self.svg(painter,'imgVector4')
            self.svg(painter,'imgVector')
            for name in ['imgVector1','imgVector2','imgVector3']:
                self.svg(painter,name)
        if phone and not companion: self.svg(painter,'imgVector5')
        painter.setPen(Qt.PenStyle.NoPen)
        for inset,alpha in ((7,5),(5,8),(3,13)):
            painter.setBrush(QColor(0,0,0,alpha))
            painter.drawRoundedRect(QRectF(*PHONE_BODY).adjusted(-inset,-inset,inset,inset),
                                    PHONE_BODY_RADIUS+inset,PHONE_BODY_RADIUS+inset)
        painter.setBrush(QColor('#040506')); painter.setPen(QPen(QColor('#505359'),1.1))
        painter.drawRoundedRect(QRectF(*PHONE_BODY),PHONE_BODY_RADIUS,PHONE_BODY_RADIUS)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255,255,255,18),.7))
        painter.drawRoundedRect(QRectF(*PHONE_BODY).adjusted(1.5,1.5,-1.5,-1.5),PHONE_BODY_RADIUS-1,PHONE_BODY_RADIUS-1)
        if not phone: return
        painter.save()
        screen = QPainterPath(); screen.addRoundedRect(QRectF(*PHONE_SCREEN),PHONE_SCREEN_RADIUS,PHONE_SCREEN_RADIUS)
        painter.setClipPath(screen)
        painter.fillRect(QRectF(*PHONE_SCREEN),QColor(COLORS['background']))
        painter.setPen(QPen(QColor(COLORS['border']),1))
        painter.setBrush(QColor(COLORS['surface']))
        painter.drawEllipse(QRectF(890,214,160,160))
        painter.setPen(QPen(QColor(COLORS['muted']),3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(936,764),QPointF(1004,764))
        painter.restore()

    @cached_property
    def video_portrait(self):
        portrait = QImage(str(self.path.parent / 'character-final/ronova-call.png'))
        return self.avatar.toImage() if portrait.isNull() else portrait

    def paint_video(self, painter):
        rect = QRectF(*PHONE_SCREEN)
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, PHONE_SCREEN_RADIUS, PHONE_SCREEN_RADIUS)
        painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        painter.fillRect(rect, QColor('#101116'))
        portrait = self.video_portrait
        scale = max(rect.width()/portrait.width(), rect.height()/portrait.height())
        size = rect.size()/scale
        source = QRectF(0,0,size.width(),size.height())
        source.moveCenter(QRectF(portrait.rect()).center())
        painter.drawImage(rect, portrait, source)
        shade = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        for position, alpha in ((0,165),(.19,115),(.29,0),(.69,0),(1,180)):
            shade.setColorAt(position, QColor(6,7,12,alpha))
        painter.fillRect(rect, shade)
        self.svg(painter,'imgVector27')
        painter.restore()

    def paint_dynamic(self,painter,motion=None,feedback=None,muted=False,incoming=False,speaker=None,video=False,enabled=None):
        feedback=feedback or {}
        painter.save()
        screen = QPainterPath(); screen.addRoundedRect(QRectF(*PHONE_SCREEN),PHONE_SCREEN_RADIUS,PHONE_SCREEN_RADIUS)
        painter.setClipPath(screen,Qt.ClipOperation.IntersectClip)
        if not video and motion is not None:
            motion.paint(painter,self.avatar,QRectF(898,222,144,144))
        elif not video:
            painter.save()
            clip = QPainterPath(); clip.addEllipse(QRectF(898,222,144,144))
            painter.setClipPath(clip,Qt.ClipOperation.IntersectClip)
            painter.drawPixmap(QRectF(898,222,144,144),self.avatar,QRectF(self.avatar.rect()))
            painter.restore()
        for key,x in (('voice',836),('end',940),('text',1044)):
            icon='answer' if incoming and key=='voice' else 'later' if incoming and key=='text' else key
            if icon=='text' and speaker is not None: icon='speaker'
            paint_call_control(painter,icon,x,feedback.get(key,0),speaker if icon=='speaker' else muted,
                               video=video,enabled=(enabled or {}).get(key,True))
        painter.restore()
