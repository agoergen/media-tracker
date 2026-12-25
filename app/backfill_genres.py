import sys
import time
import traceback
from app import db
from app.models import Movie, TVSeason
from app.services import TMDBService


def _resolve_movie_tmdb_id(movie):
    if movie.external_id and str(movie.external_id).strip().isdigit():
        return str(movie.external_id).strip()

    results = TMDBService.search_movies(movie.title)
    if not results:
        return None

    if movie.release_year:
        for res in results:
            rel = res.get('release_date') or ''
            if rel.startswith(str(movie.release_year)):
                return str(res['id'])

    return str(results[0]['id']) if results[0].get('id') else None


def _resolve_tv_tmdb_id(season):
    if season.external_id and str(season.external_id).strip().isdigit():
        return str(season.external_id).strip()

    results = TMDBService.search_tv(season.series_title)
    if not results:
        return None

    if season.release_year:
        for res in results:
            air = res.get('first_air_date') or ''
            if air.startswith(str(season.release_year)):
                return str(res['id'])

    return str(results[0]['id']) if results[0].get('id') else None


def run_backfill_genres(user_id=None, sleep_seconds=0.05):
    """Idempotently backfill TMDB genres for Movie and TVSeason rows missing genres."""
    movie_q = Movie.query.filter(db.or_(Movie.genres.is_(None), Movie.genres == ''))
    tv_q = TVSeason.query.filter(db.or_(TVSeason.genres.is_(None), TVSeason.genres == ''))

    if user_id is not None:
        movie_q = movie_q.filter(Movie.user_id == user_id)
        tv_q = tv_q.filter(TVSeason.user_id == user_id)

    movies = movie_q.order_by(Movie.id.asc()).all()
    seasons = tv_q.order_by(TVSeason.id.asc()).all()

    print(
        f"INFO: [backfill_genres] Starting TMDB genre backfill: {len(movies)} movies, {len(seasons)} TV seasons missing genres",
        file=sys.stdout,
        flush=True,
    )

    movie_cache = {}
    tv_cache = {}
    movies_updated = 0
    movies_skipped = 0
    tv_updated = 0
    tv_skipped = 0
    pending_commits = 0

    for movie in movies:
        try:
            tmdb_id = _resolve_movie_tmdb_id(movie)
            if not tmdb_id:
                print(
                    f"WARNING: [backfill_genres] No TMDB ID found for movie id={movie.id} title='{movie.title}'",
                    file=sys.stdout,
                    flush=True,
                )
                movies_skipped += 1
                continue

            if tmdb_id not in movie_cache:
                details = TMDBService.get_movie_details(int(tmdb_id))
                movie_cache[tmdb_id] = TMDBService.extract_genres(details)
                if sleep_seconds:
                    time.sleep(sleep_seconds)

            genres = movie_cache[tmdb_id]
            if genres:
                movie.genres = genres
                if not movie.external_id:
                    movie.external_id = tmdb_id
                movies_updated += 1
                pending_commits += 1
                if pending_commits >= 25:
                    db.session.commit()
                    pending_commits = 0
            else:
                print(
                    f"WARNING: [backfill_genres] TMDB returned no genres for movie id={movie.id} tmdb_id={tmdb_id} title='{movie.title}'",
                    file=sys.stdout,
                    flush=True,
                )
                movies_skipped += 1
        except Exception as exc:
            print(
                f"ERROR: [backfill_genres] Failed movie id={movie.id} title='{movie.title}': {exc}",
                file=sys.stdout,
                flush=True,
            )
            traceback.print_exc(file=sys.stdout)
            movies_skipped += 1

    if pending_commits:
        db.session.commit()
        pending_commits = 0

    for season in seasons:
        try:
            series_id = _resolve_tv_tmdb_id(season)
            if not series_id:
                print(
                    f"WARNING: [backfill_genres] No TMDB ID found for tv_season id={season.id} title='{season.series_title}'",
                    file=sys.stdout,
                    flush=True,
                )
                tv_skipped += 1
                continue

            if series_id not in tv_cache:
                details = TMDBService.get_tv_series_details(int(series_id))
                tv_cache[series_id] = TMDBService.extract_genres(details)
                if sleep_seconds:
                    time.sleep(sleep_seconds)

            genres = tv_cache[series_id]
            if genres:
                season.genres = genres
                if not season.external_id:
                    season.external_id = series_id
                tv_updated += 1
                pending_commits += 1
                if pending_commits >= 25:
                    db.session.commit()
                    pending_commits = 0
            else:
                print(
                    f"WARNING: [backfill_genres] TMDB returned no genres for tv_season id={season.id} series_id={series_id} title='{season.series_title}'",
                    file=sys.stdout,
                    flush=True,
                )
                tv_skipped += 1
        except Exception as exc:
            print(
                f"ERROR: [backfill_genres] Failed tv_season id={season.id} title='{season.series_title}': {exc}",
                file=sys.stdout,
                flush=True,
            )
            traceback.print_exc(file=sys.stdout)
            tv_skipped += 1

    if pending_commits:
        db.session.commit()

    summary = {
        "movies_updated": movies_updated,
        "movies_skipped": movies_skipped,
        "tv_updated": tv_updated,
        "tv_skipped": tv_skipped,
    }
    print(
        f"INFO: [backfill_genres] Completed TMDB genre backfill: {summary}",
        file=sys.stdout,
        flush=True,
    )
    return summary
