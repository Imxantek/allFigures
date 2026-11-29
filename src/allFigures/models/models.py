import enum
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint

db=SQLAlchemy()

class Figure(db.Model):
    __tablename__="figure"
    F_ID=db.Column(db.Integer,primary_key=True)
    C_ID=db.Column(db.Integer,db.ForeignKey('character.C_ID'),nullable=False)
    name=db.Column(db.String(500),nullable=False)
    code=db.Column(db.String(100), unique=True)
    manufacturer=db.Column(db.String(100))
    scale=db.Column(db.String(20))

    offers=db.relationship('Offer',backref='figure', lazy='selectin')

class StoreEnum(enum.Enum):
    YATTA="yatta.pl"
    DYSTRYKTZERO="dystryktzero.pl"

class StatusEnum(enum.Enum):
    AVAILABLE="available"
    PREORDER="preorder"
    UNAVAILABLE="unavailable"
    ARCHIVAL="archival"

class Offer(db.Model):
    __tablename__="offer"
    O_ID=db.Column(db.Integer,primary_key=True)
    F_ID=db.Column(db.Integer,db.ForeignKey('figure.F_ID'),nullable=False)
    link=db.Column(db.String(500),nullable=False, unique=True)
    store=db.Column(db.Enum(StoreEnum),nullable=False)
    price=db.Column(db.Numeric(precision=10, scale=2))
    status=db.Column(db.Enum(StatusEnum),nullable=False)
    offer_title=db.Column(db.String(500))
    description=db.Column(db.String(1000))
    __table_args__ = ()


    images=db.relationship('Image',backref='offer',lazy='dynamic')

class Image(db.Model):
    __tablename__="image"
    I_ID=db.Column(db.Integer,primary_key=True)
    O_ID=db.Column(db.Integer,db.ForeignKey('offer.O_ID', ondelete="CASCADE"),nullable=False)
    path=db.Column(db.String(500),nullable=False, unique=True)
    link=db.Column(db.String(500),nullable=False)

    __table_args__ = (
        UniqueConstraint('O_ID', 'link', name='uq_offer_image_link'),
    )

class Series(db.Model):
    __tablename__="series"
    S_ID=db.Column(db.Integer,primary_key=True)
    title=db.Column(db.String(100),nullable=False)

    characters=db.relationship('Character',backref='series',lazy='selectin')
    aliases=db.relationship('SeriesAlias', backref='series',lazy='selectin', cascade="all, delete-orphan")

class SeriesAlias(db.Model):
    __tablename__="series_alias"
    alias=db.Column(db.String(100),primary_key=True)
    S_ID=db.Column(db.Integer,db.ForeignKey('series.S_ID'),nullable=False)

class CharacterAlias(db.Model):
    __tablename__ = "character_alias"
    CA_ID = db.Column(db.Integer, primary_key=True)
    alias = db.Column(db.String(100), nullable=False)
    C_ID = db.Column(db.Integer, db.ForeignKey('character.C_ID'), nullable=False)


class Character(db.Model):
    __tablename__="character"
    C_ID=db.Column(db.Integer,primary_key=True)
    S_ID=db.Column(db.Integer,db.ForeignKey('series.S_ID'),nullable=False)
    name=db.Column(db.String(100),nullable=False)
    is_valid = db.Column(db.Boolean, default=False, nullable=False)

    aliases=db.relationship('CharacterAlias', backref='character',lazy='selectin', cascade="all, delete-orphan")
    figures=db.relationship('Figure',backref='character',lazy='selectin')

    __table_args__ = (
        UniqueConstraint('name', 'S_ID', name='unique_character_per_series'),
    )