from flask import Blueprint, render_template, request, redirect, url_for, flash, send_from_directory, current_app, abort, jsonify
from flask_login import login_user, logout_user, current_user, login_required
from werkzeug.utils import secure_filename
import os
import sys
import traceback
from app.services import TMDBService, IGDBService, OpenLibraryService, GoogleBooksService, ImageSearchService, WikipediaService, IBDBService, safe_from_timestamp
from app.models import Movie, TVSeason, User, Game, Book, Theater, Goal, FutureMediaGoal, BacklogItem
from app.wrapped import build_wrapped_report, get_active_wrapped_banner, get_default_period, list_available_periods, parse_period
from app import db
from datetime import datetime
from collections import OrderedDict

main = Blueprint('main', __name__)

@main.route('/posters/<path:filename>')
def serve_poster(filename):
    return send_from_directory(current_app.config['UPLOAD_FOLDER'], filename)

@main.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user, remember=True)
            return redirect(url_for('main.index'))
        flash('Invalid username or password')
    return render_template('login.html')

from functools import wraps

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, 'is_admin', False):
            flash("Administrator privileges required.", "error")
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function

def get_active_user_id():
    if current_user.is_authenticated:
        return current_user.id
    admin_user = User.query.filter_by(is_admin=True).order_by(User.id.asc()).first()
    return admin_user.id if admin_user else 1

@main.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('main.index'))

@main.route('/help')
@login_required
def help_guide():
    return render_template('help.html')

@main.route('/account', methods=['GET', 'POST'])
@login_required
def account():
    if request.method == 'POST':
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not current_user.check_password(current_password):
            flash("Current password is incorrect.")
        elif new_password != confirm_password:
            flash("New passwords do not match.")
        elif len(new_password) < 6:
            flash("New password must be at least 6 characters.")
        else:
            current_user.set_password(new_password)
            db.session.commit()
            flash("Password updated successfully!")
            return redirect(url_for('main.account'))

    return render_template('account.html')

@main.route('/account/toggle-public', methods=['POST'])
@login_required
def update_public_status():
    current_user.is_public = bool(request.form.get('is_public'))
    current_user.is_up_next_public = bool(request.form.get('is_up_next_public')) if current_user.is_public else False
    db.session.commit()
    status = "public" if current_user.is_public else "private"
    flash(f"Your ledger profile settings have been updated ({status}).")
    return redirect(url_for('main.account'))

@main.route('/admin/users')
@login_required
@admin_required
def admin_users():
    users = User.query.order_by(User.id.asc()).all()
    users_data = []
    for u in users:
        movies_count = Movie.query.filter_by(user_id=u.id).count()
        tv_count = TVSeason.query.filter_by(user_id=u.id).count()
        games_count = Game.query.filter_by(user_id=u.id).count()
        books_count = Book.query.filter_by(user_id=u.id).count()
        theater_count = Theater.query.filter_by(user_id=u.id).count()
        total_media = movies_count + tv_count + games_count + books_count + theater_count
        users_data.append({
            'user': u,
            'movies': movies_count,
            'tv': tv_count,
            'games': games_count,
            'books': books_count,
            'theater': theater_count,
            'total_media': total_media
        })
    missing_movie_genres = Movie.query.filter(db.or_(Movie.genres.is_(None), Movie.genres == '')).count()
    missing_tv_genres = TVSeason.query.filter(db.or_(TVSeason.genres.is_(None), TVSeason.genres == '')).count()
    return render_template(
        'admin_users.html',
        users=users_data,
        missing_movie_genres=missing_movie_genres,
        missing_tv_genres=missing_tv_genres,
    )

@main.route('/admin/backfill-genres', methods=['POST'])
@login_required
@admin_required
def admin_backfill_genres():
    from app.backfill_genres import run_backfill_genres
    try:
        print(f"INFO: [admin] User {current_user.id} triggered Movie & TV genre backfill", file=sys.stdout, flush=True)
        summary = run_backfill_genres()
        flash(
            f"Genre backfill complete: {summary['movies_updated']} movies and {summary['tv_updated']} TV seasons updated "
            f"({summary['movies_skipped']} movies, {summary['tv_skipped']} TV seasons skipped)."
        )
    except Exception as e:
        db.session.rollback()
        print(f"ERROR: [admin] Genre backfill failed: {str(e)}", file=sys.stdout, flush=True)
        traceback.print_exc(file=sys.stdout)
        flash(f"Error during genre backfill: {str(e)}")
    return redirect(url_for('main.admin_users'))

@main.route('/admin/users/create', methods=['POST'])
@login_required
@admin_required
def admin_create_user():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    confirm_password = request.form.get('confirm_password', '')
    is_admin = request.form.get('is_admin') == 'on'

    if not username or not password:
        flash("Username and password are required.")
        return redirect(url_for('main.admin_users'))

    if len(password) < 6:
        flash("Password must be at least 6 characters.")
        return redirect(url_for('main.admin_users'))

    if password != confirm_password:
        flash("Passwords do not match.")
        return redirect(url_for('main.admin_users'))

    if User.query.filter_by(username=username).first():
        flash(f"Username '{username}' already exists.")
        return redirect(url_for('main.admin_users'))

    new_user = User(username=username, is_admin=is_admin)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()

    flash(f"Successfully created account for '{username}'!")
    return redirect(url_for('main.admin_users'))

@main.route('/admin/users/<int:user_id>/reset-password', methods=['POST'])
@login_required
@admin_required
def admin_reset_password(user_id):
    user = User.query.get_or_404(user_id)
    new_password = request.form.get('new_password', '')

    if len(new_password) < 6:
        flash("New password must be at least 6 characters.")
        return redirect(url_for('main.admin_users'))

    user.set_password(new_password)
    db.session.commit()

    flash(f"Password reset for '{user.username}'.")
    return redirect(url_for('main.admin_users'))

@main.route('/admin/users/<int:user_id>/toggle-role', methods=['POST'])
@login_required
@admin_required
def admin_toggle_role(user_id):
    user = User.query.get_or_404(user_id)

    if user.id == current_user.id:
        flash("You cannot modify your own administrator role.")
        return redirect(url_for('main.admin_users'))

    user.is_admin = not user.is_admin
    db.session.commit()

    role_name = "Administrator" if user.is_admin else "Member"
    flash(f"Updated role for '{user.username}' to {role_name}.")
    return redirect(url_for('main.admin_users'))

@main.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def admin_delete_user(user_id):
    user = User.query.get_or_404(user_id)

    if user.id == current_user.id:
        flash("You cannot delete your own account.")
        return redirect(url_for('main.admin_users'))

    # Clean up all user data
    Movie.query.filter_by(user_id=user.id).delete()
    TVSeason.query.filter_by(user_id=user.id).delete()
    Game.query.filter_by(user_id=user.id).delete()
    Book.query.filter_by(user_id=user.id).delete()
    Theater.query.filter_by(user_id=user.id).delete()
    Goal.query.filter_by(user_id=user.id).delete()
    FutureMediaGoal.query.filter_by(user_id=user.id).delete()
    BacklogItem.query.filter_by(user_id=user.id).delete()

    db.session.delete(user)
    db.session.commit()

    flash(f"User '{user.username}' and all associated records deleted.")
    return redirect(url_for('main.admin_users'))

@main.route('/goals', methods=['GET', 'POST'])
@main.route('/goals/<int:view_year>', methods=['GET', 'POST'])
@login_required
def goals(view_year=None):
    if view_year is None:
        view_year = datetime.now().year
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'set_goals':
            movie_goal = int(request.form.get('movie_goal', 0))
            tv_goal = int(request.form.get('tv_goal', 0))
            game_goal = int(request.form.get('game_goal', 0))
            book_goal = int(request.form.get('book_goal', 0))
            
            goal = Goal.query.filter_by(user_id=current_user.id, year=view_year).first()
            if not goal:
                goal = Goal(user_id=current_user.id, year=view_year)
                db.session.add(goal)
                
            goal.movie_goal = movie_goal
            goal.tv_goal = tv_goal
            goal.game_goal = game_goal
            goal.book_goal = book_goal
            
            db.session.commit()
            flash(f"Your {view_year} goals have been updated!")
            
        elif action == 'add_future_goal':
            category = request.form.get('category')
            title = request.form.get('title', '').strip()
            if title and category:
                new_future = FutureMediaGoal(user_id=current_user.id, year=view_year, category=category, title=title)
                db.session.add(new_future)
                db.session.commit()
                flash(f"Added '{title}' to your {view_year} {category} targets!")

        elif action == 'delete_future_goal':
            goal_id = request.form.get('goal_id')
            f_goal = FutureMediaGoal.query.filter_by(id=goal_id, user_id=current_user.id).first()
            if f_goal:
                db.session.delete(f_goal)
                db.session.commit()
                flash("Target removed.")

        elif action == 'validate_targets':
            # Manual check: Scan ledger for matches to targets for the view_year
            future_goals = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=view_year).all()
            completed_count = 0
            for fg in future_goals:
                prev_status = fg.is_completed
                # Check corresponding table
                if fg.category == 'movie':
                    match = Movie.query.filter(
                        Movie.user_id == current_user.id,
                        db.extract('year', Movie.date_watched) == view_year,
                        db.or_(Movie.external_id == fg.external_id, Movie.title.ilike(fg.title)) if fg.external_id else Movie.title.ilike(fg.title)
                    ).first()
                elif fg.category == 'tv':
                    match = TVSeason.query.filter(
                        TVSeason.user_id == current_user.id,
                        db.extract('year', TVSeason.date_watched) == view_year,
                        db.or_(TVSeason.external_id == fg.external_id, TVSeason.series_title.ilike(fg.title)) if fg.external_id else TVSeason.series_title.ilike(fg.title)
                    ).first()
                elif fg.category == 'game':
                    match = Game.query.filter(
                        Game.user_id == current_user.id,
                        db.extract('year', Game.date_finished) == view_year,
                        db.or_(Game.external_id == fg.external_id, Game.title.ilike(fg.title)) if fg.external_id else Game.title.ilike(fg.title)
                    ).first()
                elif fg.category == 'book':
                    match = Book.query.filter(
                        Book.user_id == current_user.id,
                        db.extract('year', Book.date_finished) == view_year,
                        db.or_(Book.external_id == fg.external_id, Book.title.ilike(fg.title)) if fg.external_id else Book.title.ilike(fg.title)
                    ).first()
                
                fg.is_completed = True if match else False
                if fg.is_completed and not prev_status:
                    completed_count += 1
            
            db.session.commit()
            flash(f"Validation complete! {completed_count} targets newly marked as completed for {view_year}.")

        return redirect(url_for('main.goals', view_year=view_year))

    # Calculate Statistics (Relative to the view_year)
    stats = {}
    
    def get_category_stats(model, date_field):
        # Group by year and count, filter out null dates AND years >= view_year
        counts = db.session.query(
            db.extract('year', date_field).label('year'), 
            db.func.count(model.id).label('count')
        ).filter(
            model.user_id == current_user.id,
            date_field.isnot(None),
            db.extract('year', date_field) < view_year
        ).group_by('year').all()
        
        if not counts:
            return {"avg": 0, "max": 0, "max_year": "N/A"}
            
        vals = [c.count for c in counts]
        max_val = max(vals)
        max_year = [int(c.year) for c in counts if c.count == max_val][0]
        
        return {
            "avg": round(sum(vals) / len(vals), 1),
            "max": max_val,
            "max_year": max_year
        }

    stats['movies'] = get_category_stats(Movie, Movie.date_watched)
    stats['tv'] = get_category_stats(TVSeason, TVSeason.date_watched)
    stats['games'] = get_category_stats(Game, Game.date_finished)
    stats['books'] = get_category_stats(Book, Book.date_finished)

    # Current state for the viewed year
    current_goal = Goal.query.filter_by(user_id=current_user.id, year=view_year).first()
    future_goals = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=view_year).all()
    
    grouped_future = {"movie": [], "tv": [], "game": [], "book": []}
    for fg in future_goals:
        grouped_future[fg.category].append(fg)

    # List of years for navigation (all years with media + current year)
    years_with_media = set()
    for model, field in [(Movie, Movie.date_watched), (TVSeason, TVSeason.date_watched), 
                         (Game, Game.date_finished), (Book, Book.date_finished)]:
        res = db.session.query(db.extract('year', field)).filter(model.user_id == current_user.id, field.isnot(None)).distinct().all()
        years_with_media.update([int(r[0]) for r in res])
    
    years_with_media.add(datetime.now().year)
    nav_years = sorted(list(years_with_media), reverse=True)

    # Build a lookup set of queued backlog items to display queued status badge
    backlog_items = BacklogItem.query.filter_by(user_id=current_user.id).all()
    queued_set = {}
    for item in backlog_items:
        if item.external_id:
            queued_set[(item.category, item.external_id)] = True
        queued_set[(item.category, item.title.lower())] = True

    # Build backlog counts for limit checks
    backlog_counts = {
        'movie': BacklogItem.query.filter_by(user_id=current_user.id, category='movie').count(),
        'tv': BacklogItem.query.filter_by(user_id=current_user.id, category='tv').count(),
        'game': BacklogItem.query.filter_by(user_id=current_user.id, category='game').count(),
        'book': BacklogItem.query.filter_by(user_id=current_user.id, category='book').count()
    }

    return render_template('goals.html', stats=stats, current_goal=current_goal, 
                         grouped_future=grouped_future, year=view_year, nav_years=nav_years,
                         queued_set=queued_set, backlog_counts=backlog_counts)

@main.route('/')
def index():
    if not current_user.is_authenticated:
        return redirect(url_for('main.login'))
    uid = current_user.id

    # Latest 5 of each category
    recent_movies = Movie.query.filter_by(user_id=uid).order_by(Movie.date_watched.desc()).limit(5).all()
    movie_count = Movie.query.filter_by(user_id=uid).count()
    
    recent_games = Game.query.filter_by(user_id=uid).order_by(Game.date_finished.desc()).limit(5).all()
    game_count = Game.query.filter_by(user_id=uid).count()

    recent_tv = TVSeason.query.filter_by(user_id=uid).order_by(TVSeason.date_watched.desc()).limit(5).all()
    tv_count = TVSeason.query.filter_by(user_id=uid).count()

    recent_books = Book.query.filter_by(user_id=uid).order_by(Book.date_finished.desc()).limit(5).all()
    book_count = Book.query.filter_by(user_id=uid).count()

    current_year = datetime.now().year
    
    # Movies
    movies_this_year = Movie.query.filter(Movie.user_id == uid, db.extract('year', Movie.date_watched) == current_year).count()
    movies_new_this_year = Movie.query.filter(Movie.user_id == uid, db.extract('year', Movie.date_watched) == current_year, Movie.is_revisit == False).count()
    
    # Games
    games_this_year = Game.query.filter(Game.user_id == uid, db.extract('year', Game.date_finished) == current_year).count()
    games_new_this_year = Game.query.filter(Game.user_id == uid, db.extract('year', Game.date_finished) == current_year, Game.is_revisit == False).count()
    
    # TV
    tv_this_year = TVSeason.query.filter(TVSeason.user_id == uid, db.extract('year', TVSeason.date_watched) == current_year).count()
    tv_new_this_year = TVSeason.query.filter(TVSeason.user_id == uid, db.extract('year', TVSeason.date_watched) == current_year, TVSeason.is_revisit == False).count()
    
    # Books
    books_this_year = Book.query.filter(Book.user_id == uid, db.extract('year', Book.date_finished) == current_year).count()
    books_new_this_year = Book.query.filter(Book.user_id == uid, db.extract('year', Book.date_finished) == current_year, Book.is_revisit == False).count()

    theater_this_year = Theater.query.filter(Theater.user_id == uid, db.extract('year', Theater.date_watched) == current_year).count()
    recent_theater = Theater.query.filter_by(user_id=uid).order_by(Theater.date_watched.desc()).limit(5).all()
    theater_count = Theater.query.filter_by(user_id=uid).count()
    
    current_goal = Goal.query.filter_by(user_id=uid, year=current_year).first()

    # Completed Future Goals (Stars)
    stars = {
        "movie": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='movie', is_completed=True).count(),
        "tv": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='tv', is_completed=True).count(),
        "game": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='game', is_completed=True).count(),
        "book": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='book', is_completed=True).count(),
    }

    wrapped_banner = get_active_wrapped_banner()
    if not wrapped_banner and request.args.get('preview_wrapped') == '1':
        preview_period = get_default_period()
        wrapped_banner = {
            "period": preview_period,
            "badge": "Year in Review (Preview)" if preview_period.kind == 'year' else "Quarterly Wrapped (Preview)",
            "title": f"Your {preview_period.label} is ready",
            "subtitle": f"Previewing how the 15-day seasonal banner looks for {preview_period.date_range_label}.",
            "cta": f"View {preview_period.short_label} Wrapped",
        }

    return render_template('index.html', 
                         recent_movies=recent_movies, 
                         movie_count=movie_count,
                         movies_this_year=movies_this_year,
                         movies_new_this_year=movies_new_this_year,
                         recent_games=recent_games,
                         game_count=game_count,
                         games_this_year=games_this_year,
                         games_new_this_year=games_new_this_year,
                         recent_tv=recent_tv,
                         tv_count=tv_count,
                         tv_this_year=tv_this_year,
                         tv_new_this_year=tv_new_this_year,
                         recent_books=recent_books,
                         book_count=book_count,
                         books_this_year=books_this_year,
                         books_new_this_year=books_new_this_year,
                         recent_theater=recent_theater,
                         theater_count=theater_count,
                         theater_this_year=theater_this_year,
                         current_goal=current_goal,
                         stars=stars,
                         wrapped_banner=wrapped_banner)

@main.route('/wrapped')
@main.route('/wrapped/<string:period>')
@login_required
def wrapped(period=None):
    try:
        if period:
            parse_period(period)
        report = build_wrapped_report(current_user.id, period_str=period)
        available_periods = list_available_periods(current_user.id)
        if all(p.slug != report['period'].slug for p in available_periods):
            available_periods.insert(0, report['period'])
        print(
            f"INFO: [wrapped] User {current_user.id} viewed Wrapped period '{report['period'].slug}' ({report['totals']['all']} items)",
            file=sys.stdout,
            flush=True,
        )
        return render_template(
            'wrapped.html',
            report=report,
            available_periods=available_periods,
        )
    except ValueError:
        flash(f"Unknown Wrapped period '{period}'. Showing the latest recap instead.")
        return redirect(url_for('main.wrapped'))
    except Exception as e:
        print(f"ERROR: [wrapped] Failed rendering Wrapped for user {current_user.id}: {str(e)}", file=sys.stdout, flush=True)
        traceback.print_exc(file=sys.stdout)
        flash("Sorry, we couldn't build your Wrapped summary right now.")
        return redirect(url_for('main.index'))

# MOVIE ROUTES
@main.route('/movies')
@login_required
def movies_list():
    all_movies = Movie.query.filter_by(user_id=current_user.id).order_by(Movie.date_watched.asc()).all()
    
    # Group by year
    grouped = OrderedDict()
    for movie in all_movies:
        year = movie.date_watched.year if movie.date_watched else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(movie)
    
    return render_template('movies.html', grouped_movies=grouped, total_count=len(all_movies), now=datetime.now())

@main.route('/movies/search', methods=['GET', 'POST'])
@login_required
def search_movie():
    results = []
    query = request.args.get('query', '') or request.args.get('q', '')
    replace_id = request.args.get('replace_id')
    pre_date = request.args.get('pre_date', '')
    pre_loc = request.args.get('pre_loc', '')
    pre_rewatch = request.args.get('pre_rewatch', 'false')
    
    up_next = request.args.get('up_next')
    goal = request.args.get('goal')
    goal_year = request.args.get('goal_year')

    if request.method == 'POST':
        query = request.form.get('query')
        replace_id = request.form.get('replace_id')
    
    if query:
        results = TMDBService.search_movies(query)
        
    return render_template('movie_search.html', 
                         results=results, 
                         query=query, 
                         replace_id=replace_id, 
                         pre_date=pre_date, 
                         pre_loc=pre_loc, 
                         pre_rewatch=pre_rewatch,
                         up_next=up_next,
                         goal=goal,
                         goal_year=goal_year)

@main.route('/movies/add/<int:tmdb_id>', methods=['POST'])
@login_required
def add_movie(tmdb_id):
    replace_id = request.form.get('replace_id')
    details = TMDBService.get_movie_details(tmdb_id)
    
    if details:
        # Get inputs from modal form
        date_watched_str = request.form.get('date_watched')
        watched_at = request.form.get('watched_at')
        is_rewatch_input = True if request.form.get('is_rewatch') == 'on' else False
        
        try:
            date_watched = datetime.strptime(date_watched_str, '%Y-%m-%d').date() if date_watched_str else datetime.now().date()
        except ValueError:
            date_watched = datetime.now().date()

        # Extract basic info
        release_year = int(details.get('release_date', '0')[:4]) if details.get('release_date') else None
        
        # Crew & Cast
        credits = details.get('credits', {})
        crew = credits.get('crew', [])
        cast = credits.get('cast', [])
        
        director = ", ".join([c['name'] for c in crew if c['job'] == 'Director'])
        writer = ", ".join([c['name'] for c in crew if c['job'] in ['Screenplay', 'Writer']])
        leading_actors = ", ".join([c['name'] for c in cast[:5]])
        genres = TMDBService.extract_genres(details)

        # Poster
        poster_filename = None
        if details.get('poster_path'):
            poster_filename = TMDBService.download_poster(details['poster_path'])

        if replace_id:
            movie = Movie.query.filter_by(id=replace_id, user_id=current_user.id).first_or_404()
            movie.title = details.get('title')
            movie.release_year = release_year
            movie.external_id = str(tmdb_id)
            movie.director = director
            movie.writer = writer
            movie.leading_actors = leading_actors
            movie.genres = genres
            movie.plot = details.get('overview')
            movie.poster_path = poster_filename
            movie.imdb_id = details.get('imdb_id')
            movie.user_score = details.get('vote_average')
            movie.runtime = details.get('runtime')
            # Certification (Safe extraction)
            release_results = details.get('release_dates', {}).get('results', [])
            us_release = next((r for r in release_results if r['iso_3166_1'] == 'US'), {})
            certification = next((rd.get('certification') for rd in us_release.get('release_dates', []) if rd.get('certification')), None)

            movie.certification = certification
            movie.budget = details.get('budget')
            movie.revenue = details.get('revenue')
            
            # Extract trailer
            videos = details.get('videos', {}).get('results', [])
            trailer = next((v['key'] for v in videos if v['type'] == 'Trailer' and v['site'] == 'YouTube'), None)
            if trailer:
                movie.trailer_url = f"https://www.youtube.com/embed/{trailer}"

            # Wikipedia/Wikidata
            wikidata_id = details.get('external_ids', {}).get('wikidata_id')
            if wikidata_id:
                movie.wikipedia_url = f"https://www.wikidata.org/wiki/{wikidata_id}"
            
            if date_watched_str:
                movie.date_watched = date_watched
            if watched_at:
                movie.provider = watched_at
            if request.form.get('is_rewatch'):
                movie.is_revisit = is_rewatch_input
            movie.is_private = True if request.form.get('is_private') == 'on' else False
                
            flash(f"Refreshed details for {movie.title}!")
        else:
            new_movie = Movie(
                user_id=current_user.id,
                title=details.get('title'),
                date_watched=date_watched,
                release_year=release_year,
                external_id=str(tmdb_id),
                provider=watched_at,
                is_revisit=is_rewatch_input,
                is_private=True if request.form.get('is_private') == 'on' else False,
                director=director,
                writer=writer,
                leading_actors=leading_actors,
                genres=genres,
                plot=details.get('overview'),
                poster_path=poster_filename,
                imdb_id=details.get('imdb_id'),
                user_score=details.get('vote_average'),
                runtime=details.get('runtime'),
                certification=next((rd.get('certification') for rd in next((r for r in details.get('release_dates', {}).get('results', []) if r['iso_3166_1'] == 'US'), {}).get('release_dates', []) if rd.get('certification')), None),
                budget=details.get('budget'),
                revenue=details.get('revenue')
            )
            
            videos = details.get('videos', {}).get('results', [])
            trailer = next((v['key'] for v in videos if v['type'] == 'Trailer' and v['site'] == 'YouTube'), None)
            if trailer:
                new_movie.trailer_url = f"https://www.youtube.com/embed/{trailer}"

            wikidata_id = details.get('external_ids', {}).get('wikidata_id')
            if wikidata_id:
                new_movie.wikipedia_url = f"https://www.wikidata.org/wiki/{wikidata_id}"

            db.session.add(new_movie)
            
            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='movie', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(tmdb_id), FutureMediaGoal.title.ilike(new_movie.title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_movie.title}!")

            flash(f"Added {new_movie.title} to your tracker!")
        
        db.session.commit()
        return redirect(url_for('main.movies_list'))
    
    flash("Error fetching movie details from TMDB.")
    return redirect(url_for('main.search_movie'))

@main.route('/movies/edit/<int:movie_id>', methods=['POST'])
@login_required
def edit_movie(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    
    date_str = request.form.get('date_watched')
    if date_str:
        try:
            movie.date_watched = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            flash("Invalid date format.")
            return redirect(url_for('main.movies_list'))

    movie.provider = request.form.get('watched_at')
    movie.is_revisit = True if request.form.get('is_rewatch') == 'on' else False
    movie.is_private = True if request.form.get('is_private') == 'on' else False
    
    db.session.commit()
    flash(f"Updated tracking for {movie.title}.")
    return redirect(url_for('main.movies_list'))

@main.route('/movies/delete/<int:movie_id>', methods=['POST'])
@login_required
def delete_movie(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    title = movie.title
    db.session.delete(movie)
    db.session.commit()
    
    # Re-evaluate future goal status
    current_year = datetime.now().year
    still_exists = Movie.query.filter(
        Movie.user_id == current_user.id,
        db.extract('year', Movie.date_watched) == current_year,
        db.or_(Movie.external_id == str(movie.external_id), Movie.title.ilike(title))
    ).first()
    if not still_exists:
        future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=current_year, category='movie', is_completed=True).filter(
            db.or_(FutureMediaGoal.external_id == str(movie.external_id), FutureMediaGoal.title.ilike(title))
        ).first()
        if future:
            future.is_completed = False
            db.session.commit()

    flash(f"Deleted {title} from tracker.")
    return redirect(url_for('main.movies_list'))
# TV ROUTES
@main.route('/tv')
@login_required
def tv_list():
    all_seasons = TVSeason.query.filter_by(user_id=current_user.id).order_by(TVSeason.date_watched.asc()).all()
    
    grouped = OrderedDict()
    for season in all_seasons:
        year = season.date_watched.year if season.date_watched else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(season)
    
    return render_template('tv.html', grouped_seasons=grouped, total_count=len(all_seasons), now=datetime.now())

@main.route('/tv/search', methods=['GET', 'POST'])
@login_required
def search_tv():
    results = []
    query = request.args.get('query', '') or request.args.get('q', '')
    replace_id = request.args.get('replace_id')
    pre_date = request.args.get('pre_date', '')
    pre_loc = request.args.get('pre_loc', '')
    pre_rewatch = request.args.get('pre_rewatch', 'false')
    pre_season = request.args.get('pre_season', '1')
    
    up_next = request.args.get('up_next')
    goal = request.args.get('goal')
    goal_year = request.args.get('goal_year')

    if request.method == 'POST':
        query = request.form.get('query')
        replace_id = request.form.get('replace_id')
    
    if query:
        results = TMDBService.search_tv(query)
        
    return render_template('tv_search.html', 
                         results=results, 
                         query=query, 
                         replace_id=replace_id, 
                         pre_date=pre_date, 
                         pre_loc=pre_loc, 
                         pre_rewatch=pre_rewatch,
                         pre_season=pre_season,
                         up_next=up_next,
                         goal=goal,
                         goal_year=goal_year)

@main.route('/tv/add/<int:series_id>', methods=['POST'])
@login_required
def add_tv_season(series_id):
    replace_id = request.form.get('replace_id')
    season_number = int(request.form.get('season_number', 1))
    
    details = TMDBService.get_tv_details(series_id, season_number)
    
    if details:
        date_watched_str = request.form.get('date_watched')
        watched_at = request.form.get('watched_at')
        is_rewatch_input = True if request.form.get('is_rewatch') == 'on' else False
        
        try:
            date_watched = datetime.strptime(date_watched_str, '%Y-%m-%d').date() if date_watched_str else datetime.now().date()
        except ValueError:
            date_watched = datetime.now().date()

        poster_filename = None
        if details.get('poster_path'):
            poster_filename = TMDBService.download_poster(details['poster_path'])

        if replace_id:
            season = TVSeason.query.filter_by(id=replace_id, user_id=current_user.id).first_or_404()
            season.series_title = details.get('series_name')
            season.season_number = season_number
            season.external_id = str(series_id)
            season.network = details.get('network')
            season.episode_count = details.get('episode_count')
            season.poster_path = poster_filename
            season.user_score = details.get('vote_average')
            season.plot = details.get('overview')
            season.genres = details.get('genres')
            
            videos = details.get('videos', {}).get('results', [])
            trailer = next((v['key'] for v in videos if v['type'] == 'Trailer' and v['site'] == 'YouTube'), None)
            if trailer:
                season.trailer_url = f"https://www.youtube.com/embed/{trailer}"
            
            if date_watched_str:
                season.date_watched = date_watched
            if watched_at:
                season.network = watched_at
            if request.form.get('is_rewatch'):
                season.is_revisit = is_rewatch_input
            season.is_private = True if request.form.get('is_private') == 'on' else False
                
            flash(f"Refreshed details for {season.series_title} S{season.season_number}!")
        else:
            new_season = TVSeason(
                user_id=current_user.id,
                series_title=details.get('series_name'),
                season_number=season_number,
                date_watched=date_watched,
                external_id=str(series_id),
                network=watched_at or details.get('network'),
                episode_count=details.get('episode_count'),
                poster_path=poster_filename,
                user_score=details.get('vote_average'),
                plot=details.get('overview'),
                genres=details.get('genres'),
                is_revisit=is_rewatch_input,
                is_private=True if request.form.get('is_private') == 'on' else False
            )
            
            videos = details.get('videos', {}).get('results', [])
            trailer = next((v['key'] for v in videos if v['type'] == 'Trailer' and v['site'] == 'YouTube'), None)
            if trailer:
                new_season.trailer_url = f"https://www.youtube.com/embed/{trailer}"

            db.session.add(new_season)
            
            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='tv', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(series_id), FutureMediaGoal.title.ilike(new_season.series_title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_season.series_title}!")

            flash(f"Added {new_season.series_title} Season {new_season.season_number} to your tracker!")
        
        db.session.commit()
        return redirect(url_for('main.tv_list'))
    
    flash("Error fetching TV details from TMDB.")
    return redirect(url_for('main.search_tv'))

@main.route('/tv/edit/<int:season_id>', methods=['POST'])
@login_required
def edit_tv_season(season_id):
    season = TVSeason.query.filter_by(id=season_id, user_id=current_user.id).first_or_404()
    
    date_str = request.form.get('date_watched')
    if date_str:
        try:
            season.date_watched = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            flash("Invalid date format.")
            return redirect(url_for('main.tv_list'))

    season.network = request.form.get('watched_at')
    season.is_revisit = True if request.form.get('is_rewatch') == 'on' else False
    season.is_private = True if request.form.get('is_private') == 'on' else False
    
    db.session.commit()
    flash(f"Updated tracking for {season.series_title} S{season.season_number}.")
    return redirect(url_for('main.tv_list'))

@main.route('/tv/delete/<int:season_id>', methods=['POST'])
@login_required
def delete_tv_season(season_id):
    season = TVSeason.query.filter_by(id=season_id, user_id=current_user.id).first_or_404()
    series_title = season.series_title
    display_title = f"{season.series_title} S{season.season_number}"
    db.session.delete(season)
    db.session.commit()
    
    # Re-evaluate future goal status
    current_year = datetime.now().year
    still_exists = TVSeason.query.filter(
        TVSeason.user_id == current_user.id,
        db.extract('year', TVSeason.date_watched) == current_year,
        db.or_(TVSeason.external_id == str(season.external_id), TVSeason.series_title.ilike(series_title))
    ).first()
    if not still_exists:
        future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=current_year, category='tv', is_completed=True).filter(
            db.or_(FutureMediaGoal.external_id == str(season.external_id), FutureMediaGoal.title.ilike(series_title))
        ).first()
        if future:
            future.is_completed = False
            db.session.commit()
    flash(f"Deleted {display_title} from tracker.")
    return redirect(url_for('main.tv_list'))


# GAME ROUTES
@main.route('/games')
@login_required
def games_list():
    all_games = Game.query.filter_by(user_id=current_user.id).order_by(Game.date_finished.asc()).all()
    
    distinct_franchises = db.session.query(Game.franchise).distinct().filter(Game.user_id == current_user.id, Game.franchise.isnot(None), Game.franchise != '').order_by(Game.franchise).all()
    franchise_list = [f[0] for f in distinct_franchises]
    
    grouped = OrderedDict()
    for game in all_games:
        year = game.date_finished.year if game.date_finished else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(game)
    
    return render_template('games.html', grouped_games=grouped, total_count=len(all_games), now=datetime.now(), distinct_franchises=franchise_list)

@main.route('/games/search', methods=['GET', 'POST'])
@login_required
def search_game():
    results = []
    query = request.args.get('query', '') or request.args.get('q', '')
    replace_id = request.args.get('replace_id')
    pre_date = request.args.get('pre_date', '')
    pre_plat = request.args.get('pre_plat', '')
    pre_rewatch = request.args.get('pre_rewatch', 'false')
    pre_variant = request.args.get('pre_variant', '')
    exact_match = request.args.get('exact_match', '') == 'on'
    page = request.args.get('page', 1, type=int)
    if page < 1:
        page = 1
    
    up_next = request.args.get('up_next')
    goal = request.args.get('goal')
    goal_year = request.args.get('goal_year')

    distinct_franchises = db.session.query(Game.franchise).distinct().filter(Game.user_id == current_user.id, Game.franchise.isnot(None), Game.franchise != '').order_by(Game.franchise).all()
    franchise_list = [f[0] for f in distinct_franchises]
    
    if request.method == 'POST':
        query = request.form.get('query')
        replace_id = request.form.get('replace_id')
        exact_match = request.form.get('exact_match') == 'on'
        page = 1  # Reset to page 1 on new search query
        pre_date = request.form.get('pre_date', '')
        pre_plat = request.form.get('pre_plat', '')
        pre_rewatch = request.form.get('pre_rewatch', 'false')
        pre_variant = request.form.get('pre_variant', '')
    
    limit = 10
    if query:
        offset = (page - 1) * limit
        results = IGDBService.search_games(query, exact_match=exact_match, offset=offset, limit=limit)
        
    return render_template('game_search.html', 
                          results=results, 
                          query=query, 
                          exact_match=exact_match,
                          page=page,
                          limit=limit,
                          replace_id=replace_id,
                          pre_date=pre_date,
                          pre_plat=pre_plat,
                          pre_rewatch=pre_rewatch,
                          pre_variant=pre_variant,
                          datetime=datetime,
                          distinct_franchises=franchise_list,
                          up_next=up_next,
                          goal=goal,
                          goal_year=goal_year)

@main.route('/games/add/<int:igdb_id>', methods=['POST'])
@login_required
def add_game(igdb_id):
    replace_id = request.form.get('replace_id')
    details = IGDBService.get_game_details(igdb_id)
    
    if details:
        date_finished_str = request.form.get('date_finished')
        platform_played = request.form.get('platform_played')
        is_rewatch = True if request.form.get('is_rewatch') == 'on' else False
        variant = request.form.get('variant')
        franchise_input = request.form.get('franchise')
        
        try:
            date_finished = datetime.strptime(date_finished_str, '%Y-%m-%d').date() if date_finished_str else datetime.now().date()
        except ValueError:
            date_finished = datetime.now().date()

        release_date_ts = details.get('first_release_date')
        release_year = safe_from_timestamp(release_date_ts).year if release_date_ts else None
        
        involved = details.get('involved_companies', [])
        developers = ", ".join([ic['company']['name'] for ic in involved if ic.get('developer')])
        publishers = ", ".join([ic['company']['name'] for ic in involved if ic.get('publisher')])
        
        cover_filename = None
        if details.get('cover'):
            cover_filename = IGDBService.download_cover(details['cover']['url'])

        if replace_id:
            game = Game.query.filter_by(id=replace_id, user_id=current_user.id).first_or_404()
            game.title = details.get('name')
            game.release_year = release_year
            game.external_id = str(igdb_id)
            game.developer = developers
            game.publisher = publishers
            game.franchise = franchise_input or ", ".join([f['name'] for f in details.get('franchises', [])])
            game.summary = details.get('summary')
            game.genres = ", ".join([g['name'] for g in details.get('genres', [])])
            game.user_score = details.get('rating')
            game.critic_score = details.get('aggregated_rating')
            game.poster_path = cover_filename
            
            if date_finished_str:
                game.date_finished = date_finished
            if platform_played:
                game.platform_played = platform_played
            if request.form.get('is_rewatch'):
                game.is_revisit = is_rewatch
            if variant:
                game.variant = variant
            if franchise_input:
                game.franchise = franchise_input
            game.is_private = True if request.form.get('is_private') == 'on' else False
                
            flash(f"Refreshed details for {game.title}!")
        else:
            new_game = Game(
                user_id=current_user.id,
                title=details.get('name'),
                release_year=release_year,
                external_id=str(igdb_id),
                developer=developers,
                publisher=publishers,
                franchise=franchise_input or ", ".join([f['name'] for f in details.get('franchises', [])]),
                summary=details.get('summary'),
                genres=", ".join([g['name'] for g in details.get('genres', [])]),
                user_score=details.get('rating'),
                critic_score=details.get('aggregated_rating'),
                poster_path=cover_filename,
                platform_played=platform_played,
                original_platform=", ".join([p['name'] for p in details.get('platforms', [])[:3]]),
                is_revisit=is_rewatch,
                variant=variant,
                date_finished=date_finished,
                status='Finished',
                is_private=True if request.form.get('is_private') == 'on' else False
            )
            db.session.add(new_game)
            
            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='game', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(igdb_id), FutureMediaGoal.title.ilike(new_game.title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_game.title}!")

            flash(f"Added {new_game.title} to your tracker!")
        
        db.session.commit()
        return redirect(url_for('main.games_list'))
    
    flash("Error fetching game details from IGDB.")
    return redirect(url_for('main.search_game'))

@main.route('/games/edit/<int:game_id>', methods=['POST'])
@login_required
def edit_game(game_id):
    game = Game.query.filter_by(id=game_id, user_id=current_user.id).first_or_404()
    
    date_str = request.form.get('date_finished')
    if date_str:
        try:
            game.date_finished = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            flash("Invalid date format.")
            return redirect(url_for('main.games_list'))

    game.platform_played = request.form.get('platform_played')
    game.variant = request.form.get('variant')
    game.franchise = request.form.get('franchise')
    game.is_revisit = True if request.form.get('is_rewatch') == 'on' else False
    game.is_private = True if request.form.get('is_private') == 'on' else False
    
    db.session.commit()
    flash(f"Updated tracking for {game.title}.")
    return redirect(url_for('main.games_list'))

@main.route('/games/delete/<int:game_id>', methods=['POST'])
@login_required
def delete_game(game_id):
    game = Game.query.filter_by(id=game_id, user_id=current_user.id).first_or_404()
    title = game.title
    db.session.delete(game)
    db.session.commit()
    
    # Re-evaluate future goal status
    current_year = datetime.now().year
    still_exists = Game.query.filter(
        Game.user_id == current_user.id,
        db.extract('year', Game.date_finished) == current_year,
        db.or_(Game.external_id == str(game.external_id), Game.title.ilike(title))
    ).first()
    if not still_exists:
        future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=current_year, category='game', is_completed=True).filter(
            db.or_(FutureMediaGoal.external_id == str(game.external_id), FutureMediaGoal.title.ilike(title))
        ).first()
        if future:
            future.is_completed = False
            db.session.commit()

    flash(f"Deleted {title} from tracker.")
    return redirect(url_for('main.games_list'))


# BOOK ROUTES
@main.route('/books')
@login_required
def books_list():
    all_books = Book.query.filter_by(user_id=current_user.id).order_by(Book.date_finished.asc()).all()
    
    grouped = OrderedDict()
    for book in all_books:
        year = book.date_finished.year if book.date_finished else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(book)
    
    return render_template('books.html', grouped_books=grouped, total_count=len(all_books), now=datetime.now())

@main.route('/books/search', methods=['GET', 'POST'])
@login_required
def search_book():
    results = []
    query = request.args.get('query', '') or request.args.get('q', '')
    replace_id = request.args.get('replace_id')
    pre_date = request.args.get('pre_date', '')
    pre_format = request.args.get('pre_format', '')
    pre_rewatch = request.args.get('pre_rewatch', 'false')
    
    up_next = request.args.get('up_next')
    goal = request.args.get('goal')
    goal_year = request.args.get('goal_year')

    if request.method == 'POST':
        query = request.form.get('query', '').strip()
        replace_id = request.form.get('replace_id')
    
    normalized_results = []
    if query:
        raw_results = GoogleBooksService.search_books(query)
        is_google = True
        
        if raw_results == "RATE_LIMIT":
            raw_results = OpenLibraryService.search_books(query)
            is_google = False
        
        for book in raw_results:
            if is_google:
                info = book.get('volumeInfo', {})
                normalized_results.append({
                    'id': book.get('id'),
                    'title': info.get('title'),
                    'author': ", ".join(info.get('authors', [])) if info.get('authors') else 'Unknown',
                    'year': info.get('publishedDate', '')[:4],
                    'description': info.get('description', ''),
                    'thumbnail': info.get('imageLinks', {}).get('thumbnail', '').replace('http://', 'https://'),
                    'source': 'google'
                })
            else:
                normalized_results.append({
                    'id': book.get('key', '').split('/')[-1],
                    'title': book.get('title'),
                    'author': book.get('author_name', ['Unknown'])[0],
                    'year': book.get('first_publish_year', ''),
                    'description': f"Edition count: {book.get('edition_count', 0)}",
                    'thumbnail': f"https://covers.openlibrary.org/b/id/{book.get('cover_i')}-M.jpg" if book.get('cover_i') else None,
                    'source': 'openlibrary'
                })
        
    return render_template('book_search.html', 
                         results=normalized_results, 
                         query=query, 
                         replace_id=replace_id,
                         pre_date=pre_date,
                         pre_format=pre_format,
                         pre_rewatch=pre_rewatch,
                         up_next=up_next,
                         goal=goal,
                         goal_year=goal_year)

@main.route('/books/add/<book_id>', methods=['POST'])
@login_required
def add_book(book_id):
    replace_id = request.form.get('replace_id')
    source = request.form.get('source', 'google')
    
    title, author, summary, page_count, genres, release_year, cover_filename = None, None, None, None, None, None, None

    if source == 'google':
        details = GoogleBooksService.get_book_details(book_id)
        if details:
            volume_info = details.get('volumeInfo', {})
            title = volume_info.get('title')
            author = ", ".join(volume_info.get('authors', [])) if volume_info.get('authors') else 'Unknown'
            summary = volume_info.get('description', '')
            page_count = volume_info.get('pageCount')
            genres = ", ".join(volume_info.get('categories', [])) if volume_info.get('categories') else ''
            release_year = int(volume_info.get('publishedDate', '0')[:4]) if volume_info.get('publishedDate') else None
            
            image_links = volume_info.get('imageLinks', {})
            image_url = image_links.get('extraLarge') or image_links.get('large') or image_links.get('medium') or image_links.get('thumbnail')
            if image_url:
                cover_filename = GoogleBooksService.download_cover(image_url, book_id)
    else: # openlibrary
        details = OpenLibraryService.get_book_details(book_id)
        if details:
            title = details.get('title')
            author = 'Unknown' 
            desc = details.get('description', '')
            summary = desc.get('value', '') if isinstance(desc, dict) else desc
            genres = ", ".join(details.get('subjects', [])[:5]) if details.get('subjects') else ''
            covers = details.get('covers', [])
            if covers:
                cover_filename = OpenLibraryService.download_book_cover(cover_id=covers[0])
            else:
                cover_filename = OpenLibraryService.download_book_cover(ol_id=book_id)

    if not title:
        flash(f"Error fetching book details from {source.capitalize()}.")
        return redirect(url_for('main.search_book'))

    date_finished_str = request.form.get('date_finished')
    book_format = request.form.get('format')
    is_rewatch = True if request.form.get('is_rewatch') == 'on' else False
    rating = request.form.get('rating', type=float)
    
    try:
        date_finished = datetime.strptime(date_finished_str, '%Y-%m-%d').date() if date_finished_str else datetime.now().date()
    except ValueError:
        date_finished = datetime.now().date()

    if replace_id:
        book = Book.query.filter_by(id=replace_id, user_id=current_user.id).first_or_404()
        book.title = title
        book.author = author
        book.external_id = book_id
        book.summary = summary
        book.poster_path = cover_filename
        book.page_count = page_count
        book.genres = genres
        book.release_year = release_year
        
        if date_finished_str:
            book.date_finished = date_finished
        if book_format:
            book.format = book_format
        if request.form.get('is_rewatch'):
            book.is_revisit = is_rewatch
        if rating:
            book.storygraph_rating = rating
        book.is_private = True if request.form.get('is_private') == 'on' else False
            
        flash(f"Refreshed details for {book.title}!")
    else:
        new_book = Book(
            user_id=current_user.id,
            title=title,
            author=author,
            external_id=book_id,
            summary=summary,
            poster_path=cover_filename,
            page_count=page_count,
            genres=genres,
            release_year=release_year,
            format=book_format,
            is_revisit=is_rewatch,
            date_finished=date_finished,
            storygraph_rating=rating,
            is_private=True if request.form.get('is_private') == 'on' else False
        )
        db.session.add(new_book)
        
        # Check for future goal completion
        future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='book', is_completed=False).filter(
            db.or_(FutureMediaGoal.external_id == str(book_id), FutureMediaGoal.title.ilike(new_book.title))
        ).first()
        if future:
            future.is_completed = True
            flash(f"⭐ Goal Title Completed: {new_book.title}!")

        flash(f"Added {new_book.title} to your tracker!")
    
    db.session.commit()
    return redirect(url_for('main.books_list'))

@main.route('/books/edit/<int:book_id>', methods=['POST'])
@login_required
def edit_book(book_id):
    book = Book.query.filter_by(id=book_id, user_id=current_user.id).first_or_404()
    
    date_str = request.form.get('date_finished')
    if date_str:
        try:
            book.date_finished = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            flash("Invalid date format.")
            return redirect(url_for('main.books_list'))

    book.format = request.form.get('format')
    book.storygraph_rating = request.form.get('rating', type=float)
    book.is_revisit = True if request.form.get('is_rewatch') == 'on' else False
    book.is_private = True if request.form.get('is_private') == 'on' else False
    
    db.session.commit()
    flash(f"Updated tracking for {book.title}.")
    return redirect(url_for('main.books_list'))

@main.route('/books/delete/<int:book_id>', methods=['POST'])
@login_required
def delete_book(book_id):
    book = Book.query.filter_by(id=book_id, user_id=current_user.id).first_or_404()
    title = book.title
    db.session.delete(book)
    db.session.commit()
    
    # Re-evaluate future goal status
    current_year = datetime.now().year
    still_exists = Book.query.filter(
        Book.user_id == current_user.id,
        db.extract('year', Book.date_finished) == current_year,
        db.or_(Book.external_id == str(book.external_id), Book.title.ilike(title))
    ).first()
    if not still_exists:
        future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=current_year, category='book', is_completed=True).filter(
            db.or_(FutureMediaGoal.external_id == str(book.external_id), FutureMediaGoal.title.ilike(title))
        ).first()
        if future:
            future.is_completed = False
            db.session.commit()

    flash(f"Deleted {title} from tracker.")
    return redirect(url_for('main.books_list'))

# THEATER ROUTES
@main.route('/theater')
@login_required
def theater_list():
    all_shows = Theater.query.filter_by(user_id=current_user.id).order_by(Theater.date_watched.asc()).all()
    grouped = OrderedDict()
    for show in all_shows:
        year = show.date_watched.year if show.date_watched else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(show)
    return render_template('theater.html', grouped_shows=grouped, total_count=len(all_shows), now=datetime.now())

@main.route('/theater/search', methods=['GET', 'POST'])
@login_required
def search_theater():
    online_results = []
    query = request.args.get('query', '')
    update_id = request.args.get('update_id')
    pre_date = request.args.get('date')
    pre_loc = request.args.get('loc')
    
    if request.method == 'POST':
        query = request.form.get('query', '').strip()
        update_id = request.form.get('update_id')
    
    if query:
        online_results = IBDBService.search_shows(query)
        
    return render_template('theater_search.html', online_results=online_results, query=query, update_id=update_id, pre_date=pre_date, pre_loc=pre_loc)

@main.route('/theater/add-ibdb/<string:slug_id>', methods=['POST'])
@login_required
def add_theater_ibdb(slug_id):
    # LOGGING FOR DEBUGGING
    print(f"DEBUG: add_theater_ibdb request received for ID {slug_id}")
    print(f"DEBUG: request.form keys: {list(request.form.keys())}")
    print(f"DEBUG: request.files keys: {list(request.files.keys())}")

    update_id = request.form.get('update_id')
    title = request.form.get('title')
    show_type = request.form.get('show_type')
    date_watched_str = request.form.get('date_watched')
    location = request.form.get('location')
    is_rewatch = True if request.form.get('is_rewatch') == 'on' else False
    is_private = True if request.form.get('is_private') == 'on' else False
    selected_image = request.form.get('poster_url')

    # Check for manual file upload
    poster_file = request.files.get('poster_file')
    poster_filename = None

    if poster_file and poster_file.filename != '':
        # Handle manual upload (Highest priority)
        ext = poster_file.filename.split('.')[-1].lower()
        if ext not in ['jpg', 'jpeg', 'png', 'gif', 'webp']:
            ext = 'jpg' # Default extension if weird
            
        filename = secure_filename(f"theater_manual_{slug_id}.{ext}")
        save_path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
        
        # Ensure directory exists
        if not os.path.exists(current_app.config['UPLOAD_FOLDER']):
            os.makedirs(current_app.config['UPLOAD_FOLDER'], exist_ok=True)
            
        try:
            poster_file.save(save_path)
            print(f"DEBUG: Manual poster saved to {save_path}")
            poster_filename = filename
        except Exception as e:
            print(f"DEBUG: Error saving manual poster: {e}")
            flash(f"Error saving your uploaded image: {str(e)}")
    elif selected_image:
        print(f"DEBUG: Using Wikipedia image: {selected_image}")
        poster_filename = ImageSearchService.download_image(selected_image, 'theater', slug_id.split('-')[-1])
    else:
        print("DEBUG: No poster file or selected image found.")

    # 1. Fetch extra details from IBDB (Opening date, Original Theater)
    details = IBDBService.get_show_details(slug_id)
    opening_date_str = details.get('opening_date')
    original_theater = details.get('theater')
    
    # 2. Fetch rich summary and runtime from Wikipedia/Wikidata
    wiki_details = WikipediaService.get_details(title)
    summary = wiki_details.get('summary')
    runtime = wiki_details.get('runtime')
    
    try:
        date_watched = datetime.strptime(date_watched_str, '%Y-%m-%d').date() if date_watched_str else datetime.now().date()
    except ValueError:
        date_watched = datetime.now().date()

    release_year = None
    if opening_date_str:
        try:
            release_year = int(opening_date_str.split(',')[-1].strip())
        except: pass

    if update_id and update_id.strip():
        # SYNC MODE: Update existing record
        show = Theater.query.filter_by(id=int(update_id), user_id=current_user.id).first_or_404()
        show.title = title
        show.date_watched = date_watched
        show.location = location
        show.is_revisit = is_rewatch
        show.is_private = is_private
        show.release_year = release_year or show.release_year
        show.original_theater = original_theater
        show.run_time = runtime
        show.show_type = show_type
        if poster_filename:
            print(f"DEBUG: Updating existing show {update_id} with poster: {poster_filename}")
            show.poster_path = poster_filename
        show.summary = summary
        db.session.commit()
        flash(f"Synchronized {show.title} with live metadata!")
    else:
        # ADD MODE: Create new record
        print(f"DEBUG: Creating new show with poster: {poster_filename}")
        new_show = Theater(
            user_id=current_user.id,
            title=title,
            date_watched=date_watched,
            location=location,
            is_revisit=is_rewatch,
            is_private=is_private,
            release_year=release_year,
            original_theater=original_theater,
            run_time=runtime,
            show_type=show_type,
            poster_path=poster_filename,
            summary=summary
        )
        db.session.add(new_show)
        db.session.commit()
        flash(f"Added {new_show.title} to your tracker!")
        
    return redirect(url_for('main.theater_list'))

@main.route('/theater/get-posters')
@login_required
def get_theater_posters():
    query = request.args.get('query')
    if not query:
        return {"images": []}
    images = WikipediaService.search_posters(query)
    return {"images": images}

@main.route('/theater/delete/<int:show_id>', methods=['POST'])
@login_required
def delete_theater(show_id):
    show = Theater.query.filter_by(id=show_id, user_id=current_user.id).first_or_404()
    title = show.title
    db.session.delete(show)
    db.session.commit()
    flash(f"Removed {title} from your tracker.")
    return redirect(url_for('main.theater_list'))

@main.route('/backfill-theater')
@login_required
def trigger_backfill_theater():
    from app.backfill_theater import run_backfill_theater
    try:
        count = run_backfill_theater()
        flash(f"Successfully backfilled {count} theater shows!")
    except Exception as e:
        flash(f"Error during theater backfill: {str(e)}")
    return redirect(url_for('main.theater_list'))

@main.route('/backfill-games')
def trigger_backfill_games():
    from app.backfill_games import run_backfill_games
    try:
        count = run_backfill_games()
        flash(f"Successfully backfilled {count} games!")
    except Exception as e:
        flash(f"Error during game backfill: {str(e)}")
    return redirect(url_for('main.games_list'))

@main.route('/backfill-books')
def trigger_backfill_books():
    from app.backfill_books import run_backfill_books
    try:
        count = run_backfill_books()
        flash(f"Successfully backfilled {count} books!")
    except Exception as e:
        flash(f"Error during book backfill: {str(e)}")
    return redirect(url_for('main.books_list'))

@main.route('/metrics')
@main.route('/metrics/<string:view_year>')
@login_required
def metrics(view_year=None):
    # Fetch all items for logged-in user
    all_books = Book.query.filter_by(user_id=current_user.id).all()
    all_games = Game.query.filter_by(user_id=current_user.id).all()
    all_tv = TVSeason.query.filter_by(user_id=current_user.id).all()
    all_movies = Movie.query.filter_by(user_id=current_user.id).all()

    # Determine unique years with data
    data_years = set()
    for b in all_books:
        if b.date_finished:
            data_years.add(b.date_finished.year)
    for g in all_games:
        if g.date_finished:
            data_years.add(g.date_finished.year)
    for t in all_tv:
        if t.date_watched:
            data_years.add(t.date_watched.year)
    for m in all_movies:
        if m.date_watched:
            data_years.add(m.date_watched.year)

    # Ensure current year is in the list
    current_year = datetime.now().year
    data_years.add(current_year)
    sorted_years = sorted(list(data_years), reverse=True)

    # Set default view_year
    if not view_year:
        view_year = str(current_year)

    # Filter items based on selected year (or keep all for 'all')
    if view_year == 'all':
        filtered_books = all_books
        filtered_games = all_games
        filtered_tv = all_tv
        filtered_movies = all_movies
    else:
        try:
            target_year = int(view_year)
        except ValueError:
            target_year = current_year
            view_year = str(current_year)
            
        filtered_books = [b for b in all_books if b.date_finished and b.date_finished.year == target_year]
        filtered_games = [g for g in all_games if g.date_finished and g.date_finished.year == target_year]
        filtered_tv = [t for t in all_tv if t.date_watched and t.date_watched.year == target_year]
        filtered_movies = [m for m in all_movies if m.date_watched and m.date_watched.year == target_year]

    # Calculate Books Metrics
    total_books = len(filtered_books)
    
    author_counts = {}
    for b in filtered_books:
        if b.author:
            parts = [p.strip() for p in b.author.split(',') if p.strip()]
            for p in parts:
                author_counts[p] = author_counts.get(p, 0) + 1
        else:
            author_counts['Unknown'] = author_counts.get('Unknown', 0) + 1
    sorted_authors = sorted(author_counts.items(), key=lambda x: x[1], reverse=True)
    
    format_counts = {}
    for b in filtered_books:
        fmt = b.format or 'Unknown'
        format_counts[fmt] = format_counts.get(fmt, 0) + 1
    sorted_formats = sorted(format_counts.items(), key=lambda x: x[1], reverse=True)
    
    book_revisits = sum(1 for b in filtered_books if b.is_revisit)
    book_new = total_books - book_revisits

    # Calculate Games Metrics
    total_games = len(filtered_games)
    
    franchise_counts = {}
    for g in filtered_games:
        fran = g.franchise.strip() if g.franchise and g.franchise.strip() else 'No Franchise'
        franchise_counts[fran] = franchise_counts.get(fran, 0) + 1
    sorted_franchises = sorted(franchise_counts.items(), key=lambda x: x[1], reverse=True)
    
    platform_counts = {}
    for g in filtered_games:
        plat = g.platform_played or 'Unknown'
        platform_counts[plat] = platform_counts.get(plat, 0) + 1
    sorted_platforms = sorted(platform_counts.items(), key=lambda x: x[1], reverse=True)
    
    game_revisits = sum(1 for g in filtered_games if g.is_revisit)
    game_new = total_games - game_revisits

    # Calculate TV Metrics
    total_tv_seasons = len(filtered_tv)
    total_episodes = sum(s.episode_count for s in filtered_tv if s.episode_count)
    tv_revisits = sum(1 for s in filtered_tv if s.is_revisit)

    # Calculate Movies Metrics
    total_movies = len(filtered_movies)
    
    provider_counts = {}
    for m in filtered_movies:
        prov = m.provider or 'Not Specified'
        provider_counts[prov] = provider_counts.get(prov, 0) + 1
    sorted_providers = sorted(provider_counts.items(), key=lambda x: x[1], reverse=True)
    
    movie_revisits = sum(1 for m in filtered_movies if m.is_revisit)

    # Package all metrics
    metrics_data = {
        'books': {
            'total': total_books,
            'authors': sorted_authors,
            'formats': sorted_formats,
            'revisits': book_revisits,
            'new': book_new
        },
        'games': {
            'total': total_games,
            'franchises': sorted_franchises,
            'platforms': sorted_platforms,
            'revisits': game_revisits,
            'new': game_new
        },
        'tv': {
            'total_seasons': total_tv_seasons,
            'episodes': total_episodes,
            'revisits': tv_revisits
        },
        'movies': {
            'total': total_movies,
            'providers': sorted_providers,
            'revisits': movie_revisits
        }
    }

    return render_template('metrics.html',
                           view_year=view_year,
                           sorted_years=sorted_years,
                           metrics=metrics_data)

@main.route('/igdb-test')
@login_required
def igdb_test():
    import requests
    from flask import jsonify
    
    client_id = current_app.config.get('IGDB_CLIENT_ID')
    client_secret = current_app.config.get('IGDB_CLIENT_SECRET')
    
    results = {
        "client_id_configured": bool(client_id),
        "client_secret_configured": bool(client_secret),
        "client_id_value_length": len(client_id) if client_id else 0,
        "client_secret_value_length": len(client_secret) if client_secret else 0,
        "token_retrieval": "Not attempted",
        "search_retrieval": "Not attempted",
        "errors": []
    }
    
    if not client_id or not client_secret:
        results["errors"].append("Missing client_id or client_secret in config. Please verify your environment/env files.")
        return jsonify(results)
        
    # Test token retrieval
    url = "https://id.twitch.tv/oauth2/token"
    params = {
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "client_credentials"
    }
    token = None
    try:
        resp = requests.post(url, params=params, timeout=15)
        results["token_status_code"] = resp.status_code
        if resp.status_code == 200:
            data = resp.json()
            token = data.get('access_token')
            results["token_retrieval"] = "Success"
        else:
            results["token_retrieval"] = f"Failed (HTTP {resp.status_code})"
            results["errors"].append(f"Twitch Token response: {resp.text}")
    except Exception as e:
        results["token_retrieval"] = f"Exception: {str(e)}"
        results["errors"].append(f"Token exception details: {str(e)}")
        
    if token:
        # Test game search query
        search_url = "https://api.igdb.com/v4/games"
        headers = {
            "Client-ID": client_id,
            "Authorization": f"Bearer {token}"
        }
        body = 'search "Hades"; fields name; limit 2;'
        try:
            resp = requests.post(search_url, headers=headers, data=body, timeout=15)
            results["search_status_code"] = resp.status_code
            if resp.status_code == 200:
                results["search_retrieval"] = "Success"
                results["search_results"] = resp.json()
            else:
                results["search_retrieval"] = f"Failed (HTTP {resp.status_code})"
                results["errors"].append(f"IGDB Search response: {resp.text}")
        except Exception as e:
            results["search_retrieval"] = f"Exception: {str(e)}"
            results["errors"].append(f"Search exception details: {str(e)}")
            
    return jsonify(results)

@main.route('/up-next')
@login_required
def up_next():
    uid = current_user.id
    user_id = current_user.id
    print(f"INFO: [up_next] User {user_id} accessed Up Next page", file=sys.stdout)
    try:
        backlog_items = BacklogItem.query.filter_by(user_id=uid).all()
        grouped = {
            'movie': [],
            'tv': [],
            'game': [],
            'book': []
        }
        for item in backlog_items:
            if item.category in grouped:
                grouped[item.category].append(item)
                
        # Build set of goals for the current year to highlight on the Up Next page
        current_year = datetime.now().year
        goals = FutureMediaGoal.query.filter_by(user_id=uid, year=current_year).all()
        goals_set = {}
        for g in goals:
            if g.external_id:
                goals_set[(g.category, g.external_id)] = True
            goals_set[(g.category, g.title.lower())] = True

        distinct_franchises = db.session.query(Game.franchise).distinct().filter(Game.user_id == current_user.id, Game.franchise.isnot(None), Game.franchise != '').order_by(Game.franchise).all()
        franchise_list = [f[0] for f in distinct_franchises]

        return render_template('backlog.html', grouped=grouped, goals_set=goals_set, distinct_franchises=franchise_list, now=datetime.now())
    except Exception as e:
        print(f"ERROR: [up_next] Failed to retrieve Up Next items: {str(e)}", file=sys.stdout)
        traceback.print_exc(file=sys.stdout)
        flash("An error occurred loading the Up Next list.")
        return redirect(url_for('main.index'))

@main.route('/up-next/add/<category>/<external_id>', methods=['POST'])
@login_required
def add_up_next_item(category, external_id):
    user_id = current_user.id
    print(f"INFO: [up_next] User {user_id} adding category '{category}', ID '{external_id}' to Up Next", file=sys.stdout)
    
    if category not in ['movie', 'tv', 'game', 'book']:
        print(f"WARNING: [up_next] Invalid category '{category}' requested by user {user_id}", file=sys.stdout)
        flash("Invalid media category.")
        return redirect(url_for('main.up_next'))

    # Check limit of 10
    try:
        count = BacklogItem.query.filter_by(user_id=current_user.id, category=category).count()
        if count >= 10:
            print(f"WARNING: [up_next] User {user_id} attempted to add '{external_id}' to '{category}' Up Next, but the limit of 10 has been reached.", file=sys.stdout)
            flash(f"Your {category.upper()} Up Next list is full! (Limit is 10 items)")
            return redirect(request.referrer or url_for('main.up_next'))
            
        title = None
        poster_path = None
        release_year = None
        season_number = None
        game_platform = None
        book_format = None
        book_source = None

        if category == 'movie':
            existing = BacklogItem.query.filter_by(user_id=current_user.id, category='movie', external_id=str(external_id)).first()
            if existing:
                flash("This movie is already on your Up Next list!")
                return redirect(url_for('main.up_next'))
                
            details = TMDBService.get_movie_details(external_id)
            if details:
                title = details.get('title')
                release_year = int(details.get('release_date', '0')[:4]) if details.get('release_date') else None
                if details.get('poster_path'):
                    poster_path = TMDBService.download_poster(details['poster_path'])
            else:
                print(f"WARNING: [up_next] TMDB details not found for movie ID '{external_id}'", file=sys.stdout)
        elif category == 'tv':
            season_number = int(request.form.get('season_number', 1))
            existing = BacklogItem.query.filter_by(user_id=current_user.id, category='tv', external_id=str(external_id), season_number=season_number).first()
            if existing:
                flash(f"Season {season_number} of this show is already on your Up Next list!")
                return redirect(url_for('main.up_next'))
                
            details = TMDBService.get_tv_details(external_id, season_number)
            if details:
                title = details.get('series_name')
                if details.get('poster_path'):
                    poster_path = TMDBService.download_poster(details['poster_path'])
            else:
                print(f"WARNING: [up_next] TMDB details not found for TV ID '{external_id}', season '{season_number}'", file=sys.stdout)
        elif category == 'game':
            existing = BacklogItem.query.filter_by(user_id=current_user.id, category='game', external_id=str(external_id)).first()
            if existing:
                flash("This game is already on your Up Next list!")
                return redirect(url_for('main.up_next'))
                
            game_platform = request.form.get('game_platform')
            details = IGDBService.get_game_details(external_id)
            if details:
                title = details.get('name')
                release_date_ts = details.get('first_release_date')
                release_year = safe_from_timestamp(release_date_ts).year if release_date_ts else None
                if details.get('cover'):
                    poster_path = IGDBService.download_cover(details['cover']['url'])
            else:
                print(f"WARNING: [up_next] IGDB details not found for game ID '{external_id}'", file=sys.stdout)
        elif category == 'book':
            existing = BacklogItem.query.filter_by(user_id=current_user.id, category='book', external_id=str(external_id)).first()
            if existing:
                flash("This book is already on your Up Next list!")
                return redirect(url_for('main.up_next'))
                
            book_format = request.form.get('book_format')
            book_source = request.form.get('source', 'google')
            
            if book_source == 'google':
                details = GoogleBooksService.get_book_details(external_id)
                if details:
                    volume_info = details.get('volumeInfo', {})
                    title = volume_info.get('title')
                    release_year = int(volume_info.get('publishedDate', '0')[:4]) if volume_info.get('publishedDate') else None
                    image_links = volume_info.get('imageLinks', {})
                    image_url = image_links.get('extraLarge') or image_links.get('large') or image_links.get('medium') or image_links.get('thumbnail')
                    if image_url:
                        poster_path = GoogleBooksService.download_cover(image_url, external_id)
                else:
                    print(f"WARNING: [up_next] Google Books details not found for ID '{external_id}'", file=sys.stdout)
            else: # openlibrary
                details = OpenLibraryService.get_book_details(external_id)
                if details:
                    title = details.get('title')
                    covers = details.get('covers', [])
                    if covers:
                        poster_path = OpenLibraryService.download_book_cover(cover_id=covers[0])
                    else:
                        poster_path = OpenLibraryService.download_book_cover(ol_id=external_id)
                else:
                    print(f"WARNING: [up_next] OpenLibrary details not found for ID '{external_id}'", file=sys.stdout)

        if not title:
            print(f"WARNING: [up_next] Unable to retrieve title for '{category}' item with ID '{external_id}'", file=sys.stdout)
            flash(f"Error fetching details from the API for {category}.")
            return redirect(request.referrer or url_for('main.up_next'))

        new_item = BacklogItem(
            user_id=current_user.id,
            category=category,
            title=title,
            external_id=str(external_id),
            poster_path=poster_path,
            release_year=release_year,
            season_number=season_number,
            game_platform=game_platform,
            book_format=book_format,
            book_source=book_source
        )
        db.session.add(new_item)
        db.session.commit()
        print(f"INFO: [up_next] Successfully added '{title}' ({category}) to Up Next", file=sys.stdout)
        flash(f"Added {title} to your Up Next list!")
        return redirect(url_for('main.up_next'))
    except Exception as e:
        db.session.rollback()
        print(f"ERROR: [up_next] Exception while adding Up Next item: {str(e)}", file=sys.stdout)
        traceback.print_exc(file=sys.stdout)
        flash("An error occurred adding the item to your Up Next list.")
        return redirect(request.referrer or url_for('main.up_next'))

@main.route('/up-next/delete/<int:item_id>', methods=['POST'])
@login_required
def delete_up_next_item(item_id):
    user_id = current_user.id
    item = BacklogItem.query.filter_by(id=item_id, user_id=current_user.id).first_or_404()
    title = item.title
    category = item.category
    print(f"INFO: [up_next] User {user_id} deleting Up Next item {item_id} ('{title}', '{category}')", file=sys.stdout)
    try:
        db.session.delete(item)
        db.session.commit()
        print(f"INFO: [up_next] Successfully deleted Up Next item {item_id}", file=sys.stdout)
        flash(f"Removed {title} from your {category} Up Next list.")
    except Exception as e:
        db.session.rollback()
        print(f"ERROR: [up_next] Exception while deleting Up Next item {item_id}: {str(e)}", file=sys.stdout)
        traceback.print_exc(file=sys.stdout)
        flash("An error occurred removing the item from your Up Next list.")
    return redirect(url_for('main.up_next'))

@main.route('/up-next/track/<int:item_id>', methods=['POST'])
@login_required
def track_up_next_item(item_id):
    user_id = current_user.id
    item = BacklogItem.query.filter_by(id=item_id, user_id=current_user.id).first_or_404()
    category = item.category
    external_id = item.external_id
    title = item.title
    
    print(f"INFO: [up_next] User {user_id} converting Up Next item {item_id} ('{title}', '{category}') to tracked", file=sys.stdout)
    
    date_str = request.form.get('date_watched') or request.form.get('date_finished')
    try:
        completion_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else datetime.now().date()
    except ValueError:
        completion_date = datetime.now().date()

    is_rewatch = True if request.form.get('is_rewatch') == 'on' else False
    is_private = True if request.form.get('is_private') == 'on' else False

    try:
        if category == 'movie':
            details = TMDBService.get_movie_details(int(external_id))
            if not details:
                print(f"WARNING: [up_next] TMDB details not found during track for movie ID '{external_id}'", file=sys.stdout)
                flash("Error fetching movie details from TMDB.")
                return redirect(url_for('main.up_next'))
                
            release_year = int(details.get('release_date', '0')[:4]) if details.get('release_date') else None
            credits = details.get('credits', {})
            crew = credits.get('crew', [])
            cast = credits.get('cast', [])
            
            director = ", ".join([c['name'] for c in crew if c['job'] == 'Director'])
            writer = ", ".join([c['name'] for c in crew if c['job'] in ['Screenplay', 'Writer']])
            leading_actors = ", ".join([c['name'] for c in cast[:5]])
            genres = TMDBService.extract_genres(details)

            poster_filename = item.poster_path
            if not poster_filename and details.get('poster_path'):
                poster_filename = TMDBService.download_poster(details['poster_path'])

            # Certification
            release_results = details.get('release_dates', {}).get('results', [])
            us_release = next((r for r in release_results if r['iso_3166_1'] == 'US'), {})
            certification = next((rd.get('certification') for rd in us_release.get('release_dates', []) if rd.get('certification')), None)

            # Trailer
            videos = details.get('videos', {}).get('results', [])
            trailer = next((v['key'] for v in videos if v['type'] == 'Trailer' and v['site'] == 'YouTube'), None)
            trailer_url = f"https://www.youtube.com/embed/{trailer}" if trailer else None

            # Wikipedia/Wikidata
            wikidata_id = details.get('external_ids', {}).get('wikidata_id')
            wikipedia_url = f"https://www.wikidata.org/wiki/{wikidata_id}" if wikidata_id else None

            watched_at = request.form.get('watched_at')

            new_movie = Movie(
                user_id=current_user.id,
                title=details.get('title'),
                release_year=release_year,
                external_id=str(external_id),
                director=director,
                writer=writer,
                leading_actors=leading_actors,
                genres=genres,
                plot=details.get('overview'),
                poster_path=poster_filename,
                imdb_id=details.get('imdb_id'),
                user_score=details.get('vote_average'),
                runtime=details.get('runtime'),
                certification=certification,
                budget=details.get('budget'),
                revenue=details.get('revenue'),
                trailer_url=trailer_url,
                wikipedia_url=wikipedia_url,
                date_watched=completion_date,
                provider=watched_at,
                is_revisit=is_rewatch,
                is_private=is_private
            )
            db.session.add(new_movie)

            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='movie', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(external_id), FutureMediaGoal.title.ilike(new_movie.title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_movie.title}!")

            flash(f"Tracked Movie: {new_movie.title}!")

        elif category == 'tv':
            season_number_input = request.form.get('season_number')
            try:
                season_number = int(season_number_input) if season_number_input else (item.season_number or 1)
            except ValueError:
                season_number = item.season_number or 1

            details = TMDBService.get_tv_details(int(external_id), season_number)
            if not details:
                print(f"WARNING: [up_next] TMDB details not found during track for TV ID '{external_id}', season '{season_number}'", file=sys.stdout)
                flash("Error fetching TV details from TMDB.")
                return redirect(url_for('main.up_next'))

            poster_filename = item.poster_path
            if not poster_filename and details.get('poster_path'):
                poster_filename = TMDBService.download_poster(details['poster_path'])

            videos = details.get('videos', {}).get('results', [])
            trailer = next((v['key'] for v in videos if v['type'] == 'Trailer' and v['site'] == 'YouTube'), None)
            trailer_url = f"https://www.youtube.com/embed/{trailer}" if trailer else None

            watched_at = request.form.get('watched_at')

            new_season = TVSeason(
                user_id=current_user.id,
                series_title=details.get('series_name'),
                season_number=season_number,
                date_watched=completion_date,
                external_id=str(external_id),
                network=watched_at or details.get('network'),
                episode_count=details.get('episode_count'),
                poster_path=poster_filename,
                user_score=details.get('vote_average'),
                plot=details.get('overview'),
                genres=details.get('genres'),
                trailer_url=trailer_url,
                is_revisit=is_rewatch,
                is_private=is_private
            )
            db.session.add(new_season)

            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='tv', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(external_id), FutureMediaGoal.title.ilike(new_season.series_title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_season.series_title}!")

            flash(f"Tracked TV Season: {new_season.series_title} Season {new_season.season_number}!")

        elif category == 'game':
            details = IGDBService.get_game_details(int(external_id))
            if not details:
                print(f"WARNING: [up_next] IGDB details not found during track for game ID '{external_id}'", file=sys.stdout)
                flash("Error fetching game details from IGDB.")
                return redirect(url_for('main.up_next'))

            release_date_ts = details.get('first_release_date')
            release_year = safe_from_timestamp(release_date_ts).year if release_date_ts else None
            
            involved = details.get('involved_companies', [])
            developers = ", ".join([ic['company']['name'] for ic in involved if ic.get('developer')])
            publishers = ", ".join([ic['company']['name'] for ic in involved if ic.get('publisher')])
            
            poster_filename = item.poster_path
            if not poster_filename and details.get('cover'):
                poster_filename = IGDBService.download_cover(details['cover']['url'])

            orig_platforms = [p['name'] for p in details.get('platforms', [])[:3]]
            default_platform = orig_platforms[0] if orig_platforms else 'PC / Steam Deck'
            platform_played = request.form.get('platform_played') or item.game_platform or default_platform
            franchise_input = request.form.get('franchise')
            variant = request.form.get('variant')

            new_game = Game(
                user_id=current_user.id,
                title=details.get('name'),
                release_year=release_year,
                external_id=str(external_id),
                developer=developers,
                publisher=publishers,
                franchise=franchise_input or ", ".join([f['name'] for f in details.get('franchises', [])]),
                summary=details.get('summary'),
                genres=", ".join([g['name'] for g in details.get('genres', [])]),
                user_score=details.get('rating'),
                critic_score=details.get('aggregated_rating'),
                poster_path=poster_filename,
                platform_played=platform_played,
                original_platform=", ".join(orig_platforms),
                is_revisit=is_rewatch,
                variant=variant,
                date_finished=completion_date,
                status='Finished',
                is_private=is_private
            )
            db.session.add(new_game)

            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='game', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(external_id), FutureMediaGoal.title.ilike(new_game.title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_game.title}!")

            flash(f"Tracked Game: {new_game.title}!")

        elif category == 'book':
            source = item.book_source or 'google'
            title_b, author_b, summary_b, page_count_b, genres_b, release_year_b, poster_filename = None, None, None, None, None, None, None

            if source == 'google':
                details = GoogleBooksService.get_book_details(external_id)
                if details:
                    volume_info = details.get('volumeInfo', {})
                    title_b = volume_info.get('title')
                    author_b = ", ".join(volume_info.get('authors', [])) if volume_info.get('authors') else 'Unknown'
                    summary_b = volume_info.get('description', '')
                    page_count_b = volume_info.get('pageCount')
                    genres_b = ", ".join(volume_info.get('categories', [])) if volume_info.get('categories') else ''
                    release_year_b = int(volume_info.get('publishedDate', '0')[:4]) if volume_info.get('publishedDate') else None
                    
                    poster_filename = item.poster_path
                    if not poster_filename:
                        image_links = volume_info.get('imageLinks', {})
                        image_url = image_links.get('extraLarge') or image_links.get('large') or image_links.get('medium') or image_links.get('thumbnail')
                        if image_url:
                            poster_filename = GoogleBooksService.download_cover(image_url, external_id)
            else: # openlibrary
                details = OpenLibraryService.get_book_details(external_id)
                if details:
                    title_b = details.get('title')
                    author_b = 'Unknown' 
                    desc = details.get('description', '')
                    summary_b = desc.get('value', '') if isinstance(desc, dict) else desc
                    genres_b = ", ".join(details.get('subjects', [])[:5]) if details.get('subjects') else ''
                    
                    poster_filename = item.poster_path
                    if not poster_filename:
                        covers = details.get('covers', [])
                        if covers:
                            poster_filename = OpenLibraryService.download_book_cover(cover_id=covers[0])
                        else:
                            poster_filename = OpenLibraryService.download_book_cover(ol_id=external_id)

            if not title_b:
                print(f"WARNING: [up_next] Book details not found during track for book ID '{external_id}' using source '{source}'", file=sys.stdout)
                flash(f"Error fetching book details from {source.capitalize()}.")
                return redirect(url_for('main.up_next'))

            book_format = request.form.get('format') or item.book_format or 'Paperback'
            rating = request.form.get('rating', type=float)

            new_book = Book(
                user_id=current_user.id,
                title=title_b,
                author=author_b,
                external_id=str(external_id),
                summary=summary_b,
                poster_path=poster_filename,
                page_count=page_count_b,
                genres=genres_b,
                release_year=release_year_b,
                date_finished=completion_date,
                format=book_format,
                storygraph_rating=rating,
                is_revisit=is_rewatch,
                is_private=is_private
            )
            db.session.add(new_book)

            # Check for future goal completion
            future = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=datetime.now().year, category='book', is_completed=False).filter(
                db.or_(FutureMediaGoal.external_id == str(external_id), FutureMediaGoal.title.ilike(new_book.title))
            ).first()
            if future:
                future.is_completed = True
                flash(f"⭐ Goal Title Completed: {new_book.title}!")

            flash(f"Tracked Book: {new_book.title}!")

        db.session.delete(item)
        db.session.commit()
        print(f"INFO: [up_next] Successfully tracked Up Next item {item_id} and removed from Up Next", file=sys.stdout)
    except Exception as e:
        db.session.rollback()
        print(f"ERROR: [up_next] Exception while tracking Up Next item {item_id}: {str(e)}", file=sys.stdout)
        traceback.print_exc(file=sys.stdout)
        flash("An error occurred moving the item from your Up Next list to tracked.")
        
    return redirect(url_for('main.up_next'))

@main.route('/goals/add/<category>/<external_id>', methods=['POST'])
@login_required
def add_goal_target(category, external_id):
    user_id = current_user.id
    target_year = request.form.get('year', type=int) or datetime.now().year
    
    print(f"INFO: [goals] User {user_id} adding target category '{category}', ID '{external_id}' for year {target_year}", file=sys.stdout)
    
    if category not in ['movie', 'tv', 'game', 'book']:
        flash("Invalid category.")
        return redirect(url_for('main.goals', view_year=target_year))

    # Fetch details, poster, and release year
    title = None
    poster_path = None
    release_year = None

    if category == 'movie':
        details = TMDBService.get_movie_details(external_id)
        if details:
            title = details.get('title')
            release_year = int(details.get('release_date', '0')[:4]) if details.get('release_date') else None
            if details.get('poster_path'):
                poster_path = TMDBService.download_poster(details['poster_path'])
    elif category == 'tv':
        details = TMDBService.get_tv_details(external_id, 1) # Default season 1 to get show name
        if details:
            title = details.get('series_name')
            release_year = int(details.get('first_air_date', '0')[:4]) if details.get('first_air_date') else None
            if details.get('poster_path'):
                poster_path = TMDBService.download_poster(details['poster_path'])
    elif category == 'game':
        details = IGDBService.get_game_details(external_id)
        if details:
            title = details.get('name')
            release_date_ts = details.get('first_release_date')
            release_year = safe_from_timestamp(release_date_ts).year if release_date_ts else None
            if details.get('cover'):
                poster_path = IGDBService.download_cover(details['cover']['url'])
    elif category == 'book':
        source = request.form.get('source', 'google')
        if source == 'google':
            details = GoogleBooksService.get_book_details(external_id)
            if details:
                volume_info = details.get('volumeInfo', {})
                title = volume_info.get('title')
                pub_date = volume_info.get('publishedDate')
                release_year = int(pub_date[:4]) if pub_date else None
                image_links = volume_info.get('imageLinks', {})
                image_url = image_links.get('extraLarge') or image_links.get('large') or image_links.get('medium') or image_links.get('thumbnail')
                if image_url:
                    poster_path = GoogleBooksService.download_cover(image_url, external_id)
        else:
            details = OpenLibraryService.get_book_details(external_id)
            if details:
                title = details.get('title')
                pub_date = details.get('publish_date')
                if pub_date:
                    import re
                    year_match = re.search(r'\b\d{4}\b', pub_date)
                    release_year = int(year_match.group(0)) if year_match else None
                covers = details.get('covers', [])
                if covers:
                    poster_path = OpenLibraryService.download_book_cover(cover_id=covers[0])
                else:
                    poster_path = OpenLibraryService.download_book_cover(ol_id=external_id)

    if not title:
        flash(f"Error fetching details from the API for {category}.")
        return redirect(request.referrer or url_for('main.goals', view_year=target_year))

    # Check duplicate for user
    existing = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=target_year, category=category, external_id=str(external_id)).first()
    if existing:
        flash(f"'{title}' is already set as a {category} target for {target_year}!")
        return redirect(url_for('main.goals', view_year=target_year))

    # Check if there's already a string-only match or create a new one
    existing_by_title = FutureMediaGoal.query.filter_by(user_id=current_user.id, year=target_year, category=category, is_completed=False).filter(FutureMediaGoal.title.ilike(title)).first()
    if existing_by_title:
        existing_by_title.external_id = str(external_id)
        existing_by_title.poster_path = poster_path
        existing_by_title.release_year = release_year
        db.session.commit()
        flash(f"Updated '{title}' with API reference in your {target_year} targets!")
        return redirect(url_for('main.goals', view_year=target_year))

    new_target = FutureMediaGoal(
        user_id=current_user.id,
        year=target_year,
        category=category,
        title=title,
        external_id=str(external_id),
        is_completed=False,
        poster_path=poster_path,
        release_year=release_year
    )
    db.session.add(new_target)
    
    # Check if target is already completed in the ledger
    match = None
    if category == 'movie':
        match = Movie.query.filter(Movie.user_id == current_user.id, db.extract('year', Movie.date_watched) == target_year, db.or_(Movie.external_id == str(external_id), Movie.title.ilike(title))).first()
    elif category == 'tv':
        match = TVSeason.query.filter(TVSeason.user_id == current_user.id, db.extract('year', TVSeason.date_watched) == target_year, db.or_(TVSeason.external_id == str(external_id), TVSeason.series_title.ilike(title))).first()
    elif category == 'game':
        match = Game.query.filter(Game.user_id == current_user.id, db.extract('year', Game.date_finished) == target_year, db.or_(Game.external_id == str(external_id), Game.title.ilike(title))).first()
    elif category == 'book':
        match = Book.query.filter(Book.user_id == current_user.id, db.extract('year', Book.date_finished) == target_year, db.or_(Book.external_id == str(external_id), Book.title.ilike(title))).first()

    if match:
        new_target.is_completed = True
        flash(f"⭐ Target '{title}' added and marked completed based on your ledger!")
    else:
        flash(f"Added '{title}' to your {target_year} {category} targets!")

    db.session.commit()
    return redirect(url_for('main.goals', view_year=target_year))

@main.route('/goals/queue/<int:goal_id>', methods=['POST'])
@login_required
def queue_goal(goal_id):
    user_id = current_user.id
    target = FutureMediaGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    
    print(f"INFO: [goals] User {user_id} queueing goal target ID {goal_id} ({target.title}) to Up Next", file=sys.stdout)
    
    if target.is_completed:
        flash("This goal is already completed!")
        return redirect(url_for('main.goals', view_year=target.year))
        
    # Check if already in backlog
    existing = BacklogItem.query.filter_by(user_id=current_user.id, category=target.category, external_id=target.external_id).first()
    if existing:
        flash(f"'{target.title}' is already on your Up Next list!")
        return redirect(url_for('main.goals', view_year=target.year))
        
    # Check space limit in backlog
    count = BacklogItem.query.filter_by(user_id=current_user.id, category=target.category).count()
    if count >= 10:
        flash(f"Your {target.category.upper()} Up Next list is full! (Limit is 10 items)")
        return redirect(url_for('main.goals', view_year=target.year))
        
    # Create backlog item
    item = BacklogItem(
        user_id=current_user.id,
        category=target.category,
        title=target.title,
        external_id=target.external_id,
        poster_path=target.poster_path,
        release_year=target.release_year
    )
    db.session.add(item)
    db.session.commit()
    
    flash(f"Queued '{target.title}' to your Up Next list!")
    return redirect(url_for('main.goals', view_year=target.year))


# PUBLIC PROFILE VANITY ROUTES
RESERVED_USERNAMES = {
    'movies', 'tv', 'games', 'books', 'theater', 'up-next', 'metrics', 'goals', 'wrapped',
    'admin', 'login', 'logout', 'account', 'posters', 'static', 'api', 'register'
}

def get_public_user_or_404(username):
    if username.lower() in RESERVED_USERNAMES:
        abort(404)
    target_user = User.query.filter(User.username.ilike(username)).first_or_404()
    if not target_user.is_public and (not current_user.is_authenticated or current_user.id != target_user.id):
        abort(404)
    return target_user

@main.route('/<string:username>')
def public_user_dashboard(username):
    target_user = get_public_user_or_404(username)
    uid = target_user.id
    current_year = datetime.now().year
    is_owner = current_user.is_authenticated and current_user.id == target_user.id

    # Recent items
    recent_movies_q = Movie.query.filter_by(user_id=uid)
    recent_games_q = Game.query.filter_by(user_id=uid)
    recent_tv_q = TVSeason.query.filter_by(user_id=uid)
    recent_books_q = Book.query.filter_by(user_id=uid)
    recent_theater_q = Theater.query.filter_by(user_id=uid)

    if not is_owner:
        recent_movies_q = recent_movies_q.filter_by(is_private=False)
        recent_games_q = recent_games_q.filter_by(is_private=False)
        recent_tv_q = recent_tv_q.filter_by(is_private=False)
        recent_books_q = recent_books_q.filter_by(is_private=False)
        recent_theater_q = recent_theater_q.filter_by(is_private=False)

    recent_movies = recent_movies_q.order_by(Movie.date_watched.desc()).limit(5).all()
    movie_count = Movie.query.filter_by(user_id=uid).count()
    
    recent_games = recent_games_q.order_by(Game.date_finished.desc()).limit(5).all()
    game_count = Game.query.filter_by(user_id=uid).count()

    recent_tv = recent_tv_q.order_by(TVSeason.date_watched.desc()).limit(5).all()
    tv_count = TVSeason.query.filter_by(user_id=uid).count()

    recent_books = recent_books_q.order_by(Book.date_finished.desc()).limit(5).all()
    book_count = Book.query.filter_by(user_id=uid).count()

    recent_theater = recent_theater_q.order_by(Theater.date_watched.desc()).limit(5).all()
    theater_count = Theater.query.filter_by(user_id=uid).count()

    # Annual stats
    movies_this_year = Movie.query.filter(Movie.user_id == uid, db.extract('year', Movie.date_watched) == current_year).count()
    movies_new_this_year = Movie.query.filter(Movie.user_id == uid, db.extract('year', Movie.date_watched) == current_year, Movie.is_revisit == False).count()

    tv_this_year = TVSeason.query.filter(TVSeason.user_id == uid, db.extract('year', TVSeason.date_watched) == current_year).count()
    tv_new_this_year = TVSeason.query.filter(TVSeason.user_id == uid, db.extract('year', TVSeason.date_watched) == current_year, TVSeason.is_revisit == False).count()

    games_this_year = Game.query.filter(Game.user_id == uid, db.extract('year', Game.date_finished) == current_year).count()
    games_new_this_year = Game.query.filter(Game.user_id == uid, db.extract('year', Game.date_finished) == current_year, Game.is_revisit == False).count()

    books_this_year = Book.query.filter(Book.user_id == uid, db.extract('year', Book.date_finished) == current_year).count()
    books_new_this_year = Book.query.filter(Book.user_id == uid, db.extract('year', Book.date_finished) == current_year, Book.is_revisit == False).count()

    theater_this_year = Theater.query.filter(Theater.user_id == uid, db.extract('year', Theater.date_watched) == current_year).count()

    current_goal = Goal.query.filter_by(user_id=uid, year=current_year).first()

    stars = {
        "movie": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='movie', is_completed=True).count(),
        "tv": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='tv', is_completed=True).count(),
        "game": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='game', is_completed=True).count(),
        "book": FutureMediaGoal.query.filter_by(user_id=uid, year=current_year, category='book', is_completed=True).count(),
    }

    up_next_count = BacklogItem.query.filter_by(user_id=uid).count()

    return render_template('public_user_index.html',
                           profile_user=target_user,
                           recent_movies=recent_movies,
                           movie_count=movie_count,
                           movies_this_year=movies_this_year,
                           movies_new_this_year=movies_new_this_year,
                           recent_games=recent_games,
                           game_count=game_count,
                           games_this_year=games_this_year,
                           games_new_this_year=games_new_this_year,
                           recent_tv=recent_tv,
                           tv_count=tv_count,
                           tv_this_year=tv_this_year,
                           tv_new_this_year=tv_new_this_year,
                           recent_books=recent_books,
                           book_count=book_count,
                           books_this_year=books_this_year,
                           books_new_this_year=books_new_this_year,
                           recent_theater=recent_theater,
                           theater_count=theater_count,
                           theater_this_year=theater_this_year,
                           up_next_count=up_next_count,
                           current_goal=current_goal,
                           stars=stars)

@main.route('/<string:username>/up-next')
def public_user_up_next(username):
    target_user = get_public_user_or_404(username)
    is_owner = current_user.is_authenticated and current_user.id == target_user.id
    if not target_user.is_up_next_public and not is_owner:
        abort(404)
        
    backlog_items = BacklogItem.query.filter_by(user_id=target_user.id).all()
    grouped = {
        'movie': [],
        'tv': [],
        'game': [],
        'book': []
    }
    for item in backlog_items:
        if item.category in grouped:
            grouped[item.category].append(item)

    current_year = datetime.now().year
    goals = FutureMediaGoal.query.filter_by(user_id=target_user.id, year=current_year).all()
    goals_set = {}
    for g in goals:
        if g.external_id:
            goals_set[(g.category, g.external_id)] = True
        goals_set[(g.category, g.title.lower())] = True

    distinct_franchises = db.session.query(Game.franchise).distinct().filter(Game.user_id == target_user.id, Game.franchise.isnot(None), Game.franchise != '').order_by(Game.franchise).all()
    franchise_list = [f[0] for f in distinct_franchises]

    return render_template('backlog.html', profile_user=target_user, grouped=grouped, goals_set=goals_set, distinct_franchises=franchise_list, now=datetime.now())

@main.route('/<string:username>/movies')
def public_user_movies(username):
    target_user = get_public_user_or_404(username)
    is_owner = current_user.is_authenticated and current_user.id == target_user.id
    query = Movie.query.filter_by(user_id=target_user.id)
    if not is_owner:
        query = query.filter_by(is_private=False)
    all_movies = query.order_by(Movie.date_watched.asc()).all()

    grouped = OrderedDict()
    for movie in all_movies:
        year = movie.date_watched.year if movie.date_watched else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(movie)

    return render_template('movies.html', profile_user=target_user, grouped_movies=grouped, total_count=len(all_movies), now=datetime.now())

@main.route('/<string:username>/tv')
def public_user_tv(username):
    target_user = get_public_user_or_404(username)
    is_owner = current_user.is_authenticated and current_user.id == target_user.id
    query = TVSeason.query.filter_by(user_id=target_user.id)
    if not is_owner:
        query = query.filter_by(is_private=False)
    all_seasons = query.order_by(TVSeason.date_watched.asc()).all()

    grouped = OrderedDict()
    for season in all_seasons:
        year = season.date_watched.year if season.date_watched else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(season)

    return render_template('tv.html', profile_user=target_user, grouped_seasons=grouped, total_count=len(all_seasons), now=datetime.now())

@main.route('/<string:username>/games')
def public_user_games(username):
    target_user = get_public_user_or_404(username)
    is_owner = current_user.is_authenticated and current_user.id == target_user.id
    query = Game.query.filter_by(user_id=target_user.id)
    if not is_owner:
        query = query.filter_by(is_private=False)
    all_games = query.order_by(Game.date_finished.asc()).all()

    distinct_franchises = db.session.query(Game.franchise).distinct().filter(Game.user_id == target_user.id, Game.franchise.isnot(None), Game.franchise != '').order_by(Game.franchise).all()
    franchise_list = [f[0] for f in distinct_franchises]

    grouped = OrderedDict()
    for game in all_games:
        year = game.date_finished.year if game.date_finished else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(game)

    return render_template('games.html', profile_user=target_user, grouped_games=grouped, total_count=len(all_games), now=datetime.now(), distinct_franchises=franchise_list)

@main.route('/<string:username>/books')
def public_user_books(username):
    target_user = get_public_user_or_404(username)
    is_owner = current_user.is_authenticated and current_user.id == target_user.id
    query = Book.query.filter_by(user_id=target_user.id)
    if not is_owner:
        query = query.filter_by(is_private=False)
    all_books = query.order_by(Book.date_finished.asc()).all()

    grouped = OrderedDict()
    for book in all_books:
        year = book.date_finished.year if book.date_finished else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(book)

    return render_template('books.html', profile_user=target_user, grouped_books=grouped, total_count=len(all_books), now=datetime.now())

@main.route('/<string:username>/theater')
def public_user_theater(username):
    target_user = get_public_user_or_404(username)
    is_owner = current_user.is_authenticated and current_user.id == target_user.id
    query = Theater.query.filter_by(user_id=target_user.id)
    if not is_owner:
        query = query.filter_by(is_private=False)
    all_shows = query.order_by(Theater.date_watched.asc()).all()

    grouped = OrderedDict()
    for show in all_shows:
        year = show.date_watched.year if show.date_watched else "Unknown"
        if year not in grouped:
            grouped[year] = []
        grouped[year].append(show)

    return render_template('theater.html', profile_user=target_user, grouped_shows=grouped, total_count=len(all_shows), now=datetime.now())


