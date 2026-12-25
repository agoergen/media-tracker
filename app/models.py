from app import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, server_default='false', nullable=False)
    is_public = db.Column(db.Boolean, default=False, server_default='false', nullable=False)
    is_up_next_public = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class InviteToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    used_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    is_revoked = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

class Movie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    date_watched = db.Column(db.Date)
    release_year = db.Column(db.Integer)
    is_revisit = db.Column(db.Boolean, default=False)
    external_id = db.Column(db.String(100))
    provider = db.Column(db.String(100))
    director = db.Column(db.Text)
    writer = db.Column(db.Text)
    leading_actors = db.Column(db.Text)
    plot = db.Column(db.Text)
    poster_path = db.Column(db.String(255))
    imdb_id = db.Column(db.String(20))
    user_score = db.Column(db.Float)
    runtime = db.Column(db.Integer)
    certification = db.Column(db.String(20))
    budget = db.Column(db.BigInteger)
    revenue = db.Column(db.BigInteger)
    trailer_url = db.Column(db.String(255))
    wikipedia_url = db.Column(db.String(255))
    genres = db.Column(db.Text)
    is_private = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

class Game(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    date_finished = db.Column(db.Date)
    release_year = db.Column(db.Integer)
    is_revisit = db.Column(db.Boolean, default=False)
    external_id = db.Column(db.String(100))
    publisher = db.Column(db.String(255))
    developer = db.Column(db.String(255))
    platform_played = db.Column(db.String(100))
    original_platform = db.Column(db.String(100))
    franchise = db.Column(db.String(255))
    status = db.Column(db.String(50)) # Backlog, In Progress, Finished, DNF
    variant = db.Column(db.String(100)) # Modded, Hard Mode, etc.
    summary = db.Column(db.Text)
    genres = db.Column(db.String(255))
    user_score = db.Column(db.Float)
    critic_score = db.Column(db.Float)
    poster_path = db.Column(db.String(255)) # Local path to cover art
    is_private = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    date_finished = db.Column(db.Date)
    release_year = db.Column(db.Integer)
    is_revisit = db.Column(db.Boolean, default=False)
    external_id = db.Column(db.String(100))
    author = db.Column(db.Text)
    format = db.Column(db.String(100))
    storygraph_rating = db.Column(db.Float)
    summary = db.Column(db.Text)
    poster_path = db.Column(db.String(255))
    page_count = db.Column(db.Integer)
    genres = db.Column(db.Text)
    google_books_url = db.Column(db.String(255))
    is_private = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

class Theater(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.Text, nullable=False)
    date_watched = db.Column(db.Date)
    is_revisit = db.Column(db.Boolean, default=False)
    location = db.Column(db.String(255)) # Where you saw it
    release_year = db.Column(db.Integer) # Original opening year
    original_theater = db.Column(db.Text) # Original Broadway house
    run_time = db.Column(db.Integer) # In minutes
    show_type = db.Column(db.String(100)) # Play, Musical
    poster_path = db.Column(db.String(255))
    summary = db.Column(db.Text)
    is_private = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

class Goal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    movie_goal = db.Column(db.Integer, default=0)
    tv_goal = db.Column(db.Integer, default=0)
    game_goal = db.Column(db.Integer, default=0)
    book_goal = db.Column(db.Integer, default=0)
    
    __table_args__ = (db.UniqueConstraint('user_id', 'year', name='unique_user_year_goal'),)

class FutureMediaGoal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(50), nullable=False) # movie, tv, game, book
    title = db.Column(db.String(255), nullable=False)
    is_completed = db.Column(db.Boolean, default=False)
    external_id = db.Column(db.String(100))
    poster_path = db.Column(db.String(255))
    release_year = db.Column(db.Integer)

class TVSeason(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    series_title = db.Column(db.String(255), nullable=False)
    season_number = db.Column(db.Integer)
    date_watched = db.Column(db.Date)
    release_year = db.Column(db.Integer)
    is_revisit = db.Column(db.Boolean, default=False)
    external_id = db.Column(db.String(100))
    network = db.Column(db.String(100))
    episode_count = db.Column(db.Integer)
    poster_path = db.Column(db.String(255))
    user_score = db.Column(db.Float)
    plot = db.Column(db.Text)
    trailer_url = db.Column(db.String(255))
    imdb_id = db.Column(db.String(20))
    genres = db.Column(db.Text)
    is_private = db.Column(db.Boolean, default=False, server_default='false', nullable=False)

class BacklogItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    category = db.Column(db.String(50), nullable=False) # 'movie', 'tv', 'game', 'book'
    title = db.Column(db.String(255), nullable=False)
    external_id = db.Column(db.String(100), nullable=False)
    poster_path = db.Column(db.String(255))
    release_year = db.Column(db.Integer)
    
    # Category-specific fields
    season_number = db.Column(db.Integer) # for TV
    game_platform = db.Column(db.String(100)) # for Games
    book_format = db.Column(db.String(100)) # for Books
    book_source = db.Column(db.String(50)) # for Books ('google' or 'openlibrary')
