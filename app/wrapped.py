from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
import re


QUARTER_DATE_RANGES = {
    1: ((1, 1), (3, 31)),
    2: ((4, 1), (6, 30)),
    3: ((7, 1), (9, 30)),
    4: ((10, 1), (12, 31)),
}

BANNER_WINDOW_DAYS = 15  # Days 1–15 of Jan, Apr, Jul, Oct


@dataclass(frozen=True)
class WrappedPeriod:
    slug: str
    kind: str  # 'year' or 'quarter'
    year: int
    quarter: int  # 1-4 for quarter, None for year
    start_date: date
    end_date: date
    label: str
    short_label: str
    date_range_label: str


def _format_date_range(start_d, end_d):
    if start_d.year == end_d.year:
        if start_d.month == end_d.month:
            return f"{start_d.strftime('%b')} {start_d.day} – {end_d.day}, {end_d.year}"
        return f"{start_d.strftime('%b')} {start_d.day} – {end_d.strftime('%b')} {end_d.day}, {end_d.year}"
    return f"{start_d.strftime('%b')} {start_d.day}, {start_d.year} – {end_d.strftime('%b')} {end_d.day}, {end_d.year}"


def _format_week_range(week_start, week_end):
    if week_start.month == week_end.month:
        return f"{week_start.strftime('%b')} {week_start.day} – {week_end.day}"
    return f"{week_start.strftime('%b')} {week_start.day} – {week_end.strftime('%b')} {week_end.day}"


def parse_period(period_str):
    """Parse 'YYYY' or 'YYYY-q[1-4]' into a WrappedPeriod."""
    if not period_str or not isinstance(period_str, str):
        raise ValueError("Period string is required.")

    cleaned = period_str.strip().lower()

    year_match = re.fullmatch(r'(\d{4})', cleaned)
    if year_match:
        year = int(year_match.group(1))
        if year < 1900 or year > 2100:
            raise ValueError(f"Year out of range: {year}")
        start_d = date(year, 1, 1)
        end_d = date(year, 12, 31)
        return WrappedPeriod(
            slug=f"{year}",
            kind='year',
            year=year,
            quarter=None,
            start_date=start_d,
            end_date=end_d,
            label=f"{year} Year in Review",
            short_label=f"{year} Full Year",
            date_range_label=_format_date_range(start_d, end_d),
        )

    quarter_match = re.fullmatch(r'(\d{4})-q([1-4])', cleaned)
    if quarter_match:
        year = int(quarter_match.group(1))
        quarter = int(quarter_match.group(2))
        if year < 1900 or year > 2100:
            raise ValueError(f"Year out of range: {year}")
        (sm, sd), (em, ed) = QUARTER_DATE_RANGES[quarter]
        start_d = date(year, sm, sd)
        end_d = date(year, em, ed)
        return WrappedPeriod(
            slug=f"{year}-q{quarter}",
            kind='quarter',
            year=year,
            quarter=quarter,
            start_date=start_d,
            end_date=end_d,
            label=f"Q{quarter} {year} Wrapped",
            short_label=f"Q{quarter} {year}",
            date_range_label=_format_date_range(start_d, end_d),
        )

    raise ValueError(f"Unsupported Wrapped period: '{period_str}'")


def get_active_wrapped_banner(today=None):
    """Return dashboard banner metadata during Jan/Apr/Jul/Oct days 1–15, else None."""
    today = today or date.today()
    if not (1 <= today.day <= BANNER_WINDOW_DAYS):
        return None

    if today.month == 1:
        period = parse_period(str(today.year - 1))
        return {
            "period": period,
            "badge": "Year in Review",
            "title": f"Your {period.year} Year in Review is ready",
            "subtitle": f"See what defined your {period.year} across movies, TV, games, and books.",
            "cta": f"View {period.year} Wrapped",
        }
    if today.month == 4:
        period = parse_period(f"{today.year}-q1")
        return {
            "period": period,
            "badge": "Quarterly Wrapped",
            "title": f"Your Q1 {period.year} Wrapped is ready",
            "subtitle": "A plain-language recap of what you watched, played, and read from January through March.",
            "cta": f"View Q1 {period.year} Wrapped",
        }
    if today.month == 7:
        period = parse_period(f"{today.year}-q2")
        return {
            "period": period,
            "badge": "Quarterly Wrapped",
            "title": f"Your Q2 {period.year} Wrapped is ready",
            "subtitle": "A plain-language recap of what you watched, played, and read from April through June.",
            "cta": f"View Q2 {period.year} Wrapped",
        }
    if today.month == 10:
        period = parse_period(f"{today.year}-q3")
        return {
            "period": period,
            "badge": "Quarterly Wrapped",
            "title": f"Your Q3 {period.year} Wrapped is ready",
            "subtitle": "A plain-language recap of what you watched, played, and read from July through September.",
            "cta": f"View Q3 {period.year} Wrapped",
        }

    return None


def get_default_period(today=None):
    """Return the active banner period if in-window, else the most recently completed period."""
    today = today or date.today()
    banner = get_active_wrapped_banner(today)
    if banner:
        return banner["period"]

    if today.month in (1, 2, 3):
        return parse_period(str(today.year - 1))
    if today.month in (4, 5, 6):
        return parse_period(f"{today.year}-q1")
    if today.month in (7, 8, 9):
        return parse_period(f"{today.year}-q2")
    return parse_period(f"{today.year}-q3")


def _split_csv(value):
    if not value:
        return []
    return [part.strip() for part in str(value).split(',') if part and part.strip()]


def _format_counter(counter, limit=6):
    if not counter:
        return []
    items = sorted(counter.items(), key=lambda x: (-x[1], x[0].lower()))[:limit]
    max_count = items[0][1]
    total = sum(counter.values())
    return [
        {
            "name": name,
            "count": count,
            "bar_pct": round((count / max_count) * 100) if max_count else 0,
            "share_pct": round((count / total) * 100) if total else 0,
        }
        for name, count in items
    ]


def _join_natural(parts):
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + f", and {parts[-1]}"


def _plural(count, singular, plural=None):
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {word}"


def _sample_evenly(items, max_items):
    if len(items) <= max_items:
        return list(items)
    if max_items <= 1:
        return [items[0]] if items else []
    step = (len(items) - 1) / (max_items - 1)
    indices = [round(i * step) for i in range(max_items)]
    return [items[idx] for idx in indices]


def _extract_movie_posters(movies, max_posters=15):
    seen = set()
    ordered = sorted(
        [m for m in movies if getattr(m, 'poster_path', None)],
        key=lambda m: (getattr(m, 'date_watched', None) or date.min, getattr(m, 'title', '') or ''),
    )
    unique = []
    for m in ordered:
        key = str(m.external_id) if getattr(m, 'external_id', None) else (m.title or '').strip().lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append({
            "title": m.title,
            "poster_path": m.poster_path.lstrip('/'),
            "release_year": getattr(m, 'release_year', None),
            "date_watched": getattr(m, 'date_watched', None),
            "provider": getattr(m, 'provider', None),
        })

    sampled = _sample_evenly(unique, max_posters)
    extra = max(0, len(unique) - len(sampled))
    return sampled, extra


def _compute_busiest_weeks(movies, tv_seasons, games, books, limit=3):
    weeks = defaultdict(list)

    for m in movies:
        d = getattr(m, 'date_watched', None)
        if d:
            week_start = d - timedelta(days=d.weekday())
            weeks[week_start].append({"category": "movie", "title": m.title, "date": d})

    for s in tv_seasons:
        d = getattr(s, 'date_watched', None)
        if d:
            week_start = d - timedelta(days=d.weekday())
            label = f"{s.series_title} (S{s.season_number})" if getattr(s, 'season_number', None) else s.series_title
            weeks[week_start].append({"category": "tv", "title": label, "date": d})

    for g in games:
        d = getattr(g, 'date_finished', None)
        if d:
            week_start = d - timedelta(days=d.weekday())
            weeks[week_start].append({"category": "game", "title": g.title, "date": d})

    for b in books:
        d = getattr(b, 'date_finished', None)
        if d:
            week_start = d - timedelta(days=d.weekday())
            weeks[week_start].append({"category": "book", "title": b.title, "date": d})

    if not weeks:
        return []

    ranked = sorted(weeks.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:limit]
    results = []
    for week_start, items in ranked:
        week_end = week_start + timedelta(days=6)
        breakdown = Counter(item["category"] for item in items)
        items_sorted = sorted(items, key=lambda x: (x["date"], x["title"] or ""))
        results.append({
            "week_start": week_start,
            "week_end": week_end,
            "label": _format_week_range(week_start, week_end),
            "count": len(items),
            "breakdown": {
                "movie": breakdown.get("movie", 0),
                "tv": breakdown.get("tv", 0),
                "game": breakdown.get("game", 0),
                "book": breakdown.get("book", 0),
            },
            "entries": items_sorted,
        })
    return results


def _build_narrative(period, totals, genres, authors, platforms, streaming, busiest_weeks, yoy, goals_summary):
    total_items = totals["all"]
    if total_items == 0:
        return {
            "headline": f"A quiet {period.short_label}.",
            "paragraphs": [
                f"You didn't log any movies, TV seasons, games, or books during {period.date_range_label}. "
                f"Once items are logged in this window, your plain-language recap will appear right here."
            ],
        }

    # Headline
    top_genre_name = genres["overall"][0]["name"] if genres["overall"] else None
    if period.kind == 'year':
        headline = (
            f"{period.year} was a {top_genre_name}-fueled year."
            if top_genre_name
            else f"Your {period.year} in {_plural(total_items, 'title')}."
        )
    else:
        headline = (
            f"{period.short_label} leaned heavily into {top_genre_name}."
            if top_genre_name
            else f"{_plural(total_items, 'title')} logged in {period.short_label}."
        )

    paragraphs = []

    # Paragraph 1: Volume, mix, revisit ratio, and YoY (for annual)
    cat_bits = []
    if totals["movie"]:
        cat_bits.append(_plural(totals["movie"], "movie"))
    if totals["tv"]:
        tv_str = _plural(totals["tv"], "TV season")
        if totals["tv_episodes"]:
            tv_str += f" ({totals['tv_episodes']:,} episodes)"
        cat_bits.append(tv_str)
    if totals["game"]:
        cat_bits.append(_plural(totals["game"], "game"))
    if totals["book"]:
        book_str = _plural(totals["book"], "book")
        if totals["book_pages"]:
            book_str += f" ({totals['book_pages']:,} pages)"
        cat_bits.append(book_str)

    intro_prefix = f"In {period.year}" if period.kind == 'year' else f"During {period.short_label}"
    p1 = f"{intro_prefix}, you logged {_plural(total_items, 'title')}: {_join_natural(cat_bits)}."

    if totals["movie_runtime_hours"] >= 1:
        p1 += f" Movies alone added up to about {totals['movie_runtime_hours']:g} hours of screen time."

    revisit_pct = round((totals["revisits"] / total_items) * 100) if total_items else 0
    if totals["revisits"] == 0:
        p1 += " Every single entry was a brand-new experience."
    elif revisit_pct >= 30:
        p1 += f" Comfort favorites played a big role, making up {revisit_pct}% of your log ({_plural(totals['revisits'], 'revisit')})."
    else:
        p1 += f" Most of it was fresh territory — {100 - revisit_pct}% new discoveries and {revisit_pct}% revisits."

    if yoy and yoy["prior_total"] > 0:
        delta = yoy["delta"]
        pct = abs(yoy["pct_change"])
        if delta > 0:
            p1 += f" Overall, that's up {delta} ({pct}%) compared to {yoy['prior_year']}."
        elif delta < 0:
            p1 += f" Overall, that's down {abs(delta)} ({pct}%) compared to {yoy['prior_year']}."
        else:
            p1 += f" That matched your exact {yoy['prior_year']} total to the item."

    paragraphs.append(p1)

    # Paragraph 2: Genres across all media types
    if genres["overall"]:
        top_overall = [g["name"] for g in genres["overall"][:3]]
        genre_parts = [f"Across all media, your taste gravitated toward {_join_natural(top_overall)}."]

        cat_genre_notes = []
        label_map = [("movie", "movies"), ("tv", "TV"), ("game", "games"), ("book", "books")]
        for key, label in label_map:
            cat_top = genres["by_category"].get(key) or []
            if cat_top:
                lead = cat_top[0]["name"]
                cat_genre_notes.append(f"{lead} in {label}")
        if len(cat_genre_notes) >= 2:
            genre_parts.append(f"By category, the standouts were {_join_natural(cat_genre_notes)}.")
        paragraphs.append(" ".join(genre_parts))

    # Paragraph 3: Streaming services, game platforms, and book authors
    taste_sentences = []
    if streaming["combined"]:
        top_services = [s["name"] for s in streaming["combined"][:2]]
        svc_phrase = f"For movies and TV, you spent the most time on {_join_natural(top_services)}"
        if len(streaming["combined"]) == 1:
            svc_phrase += f" ({_plural(streaming['combined'][0]['count'], 'watch')})."
        else:
            svc_phrase += "."
        taste_sentences.append(svc_phrase)

    if platforms:
        top_plat = platforms[0]
        if len(platforms) > 1:
            second_plat = platforms[1]
            taste_sentences.append(
                f"In gaming, {top_plat['name']} led the pack ({_plural(top_plat['count'], 'game')}), "
                f"followed by {second_plat['name']} ({second_plat['count']})."
            )
        else:
            taste_sentences.append(
                f"All of your gaming happened on {top_plat['name']} ({_plural(top_plat['count'], 'game')})."
            )

    if authors:
        top_author = authors[0]
        if top_author["count"] > 1:
            taste_sentences.append(
                f"On the reading side, {top_author['name']} was your most-read author with {_plural(top_author['count'], 'book')}."
            )
        else:
            sample_authors = [a["name"] for a in authors[:3]]
            taste_sentences.append(
                f"Your reading list spread across distinct voices including {_join_natural(sample_authors)}."
            )

    if taste_sentences:
        paragraphs.append(" ".join(taste_sentences))

    # Paragraph 4: Busiest week + Full-Year goals recap
    closing_parts = []
    if busiest_weeks:
        peak = busiest_weeks[0]
        sample_titles = [item["title"] for item in peak["entries"][:3] if item.get("title")]
        peak_sentence = (
            f"Your busiest stretch was the week of {peak['label']}, when you logged "
            f"{_plural(peak['count'], 'item')}"
        )
        if sample_titles:
            remaining = peak["count"] - len(sample_titles)
            if remaining > 0:
                peak_sentence += f" — including {', '.join(sample_titles)}, and {remaining} more"
            else:
                peak_sentence += f" — including {_join_natural(sample_titles)}"
        peak_sentence += "."
        closing_parts.append(peak_sentence)

    if goals_summary and goals_summary["categories"]:
        met_cats = [c["label"] for c in goals_summary["categories"] if c["met_new"]]
        total_goal_cats = len(goals_summary["categories"])
        if met_cats:
            if len(met_cats) == total_goal_cats:
                closing_parts.append(
                    f"You hit every single {period.year} new-media goal ({_join_natural(met_cats)})!"
                )
            else:
                closing_parts.append(
                    f"On your {period.year} goals, you cleared your new-media target for {_join_natural(met_cats)}."
                )
        else:
            closing_parts.append(
                f"You tracked progress against {total_goal_cats} category goals in {period.year}."
            )

        if goals_summary["targets_total"] > 0:
            closing_parts.append(
                f"You also checked off {goals_summary['targets_completed']} of "
                f"{goals_summary['targets_total']} target titles for the year."
            )

    if closing_parts:
        paragraphs.append(" ".join(closing_parts))

    return {
        "headline": headline,
        "paragraphs": paragraphs,
    }


def compute_wrapped_from_items(
    period,
    movies,
    tv_seasons,
    games,
    books,
    prior_year_total=None,
    year_goal=None,
    target_goals=None,
    max_posters=15,
):
    """Pure-Python aggregation and narrative builder for a Wrapped period."""
    movie_revisits = sum(1 for m in movies if getattr(m, 'is_revisit', False))
    tv_revisits = sum(1 for s in tv_seasons if getattr(s, 'is_revisit', False))
    game_revisits = sum(1 for g in games if getattr(g, 'is_revisit', False))
    book_revisits = sum(1 for b in books if getattr(b, 'is_revisit', False))

    total_items = len(movies) + len(tv_seasons) + len(games) + len(books)
    total_revisits = movie_revisits + tv_revisits + game_revisits + book_revisits
    movie_runtime_min = sum((getattr(m, 'runtime', 0) or 0) for m in movies)

    totals = {
        "all": total_items,
        "new": total_items - total_revisits,
        "revisits": total_revisits,
        "movie": len(movies),
        "movie_new": len(movies) - movie_revisits,
        "tv": len(tv_seasons),
        "tv_new": len(tv_seasons) - tv_revisits,
        "tv_episodes": sum((getattr(s, 'episode_count', 0) or 0) for s in tv_seasons),
        "game": len(games),
        "game_new": len(games) - game_revisits,
        "book": len(books),
        "book_new": len(books) - book_revisits,
        "book_pages": sum((getattr(b, 'page_count', 0) or 0) for b in books),
        "movie_runtime_minutes": movie_runtime_min,
        "movie_runtime_hours": round(movie_runtime_min / 60, 1) if movie_runtime_min else 0,
    }

    # Genres across all 4 categories
    overall_genres = Counter()
    movie_genres = Counter()
    tv_genres = Counter()
    game_genres = Counter()
    book_genres = Counter()

    for m in movies:
        for g in _split_csv(getattr(m, 'genres', None)):
            movie_genres[g] += 1
            overall_genres[g] += 1
    for s in tv_seasons:
        for g in _split_csv(getattr(s, 'genres', None)):
            tv_genres[g] += 1
            overall_genres[g] += 1
    for gm in games:
        for g in _split_csv(getattr(gm, 'genres', None)):
            game_genres[g] += 1
            overall_genres[g] += 1
    for b in books:
        for g in _split_csv(getattr(b, 'genres', None)):
            book_genres[g] += 1
            overall_genres[g] += 1

    genres = {
        "overall": _format_counter(overall_genres, limit=8),
        "by_category": {
            "movie": _format_counter(movie_genres, limit=5),
            "tv": _format_counter(tv_genres, limit=5),
            "game": _format_counter(game_genres, limit=5),
            "book": _format_counter(book_genres, limit=5),
        },
    }

    # Book authors & formats
    author_counter = Counter()
    format_counter = Counter()
    for b in books:
        for auth in _split_csv(getattr(b, 'author', None)):
            if auth.lower() != 'unknown':
                author_counter[auth] += 1
        fmt = (getattr(b, 'format', None) or '').strip()
        if fmt and fmt.lower() != 'unknown':
            format_counter[fmt] += 1

    authors = _format_counter(author_counter, limit=6)
    book_formats = _format_counter(format_counter, limit=5)

    # Game platforms & franchises
    platform_counter = Counter()
    franchise_counter = Counter()
    for gm in games:
        plat = (getattr(gm, 'platform_played', None) or '').strip()
        if plat and plat.lower() != 'unknown':
            platform_counter[plat] += 1
        fran = (getattr(gm, 'franchise', None) or '').strip()
        if fran:
            franchise_counter[fran] += 1

    platforms = _format_counter(platform_counter, limit=6)
    franchises = _format_counter(franchise_counter, limit=5)

    # Streaming services / providers (Movies + TV)
    movie_services = Counter()
    tv_services = Counter()
    combined_services = Counter()
    ignored_services = {'', 'unknown', 'not specified'}

    for m in movies:
        prov = (getattr(m, 'provider', None) or '').strip()
        if prov.lower() not in ignored_services:
            movie_services[prov] += 1
            combined_services[prov] += 1
    for s in tv_seasons:
        net = (getattr(s, 'network', None) or '').strip()
        if net.lower() not in ignored_services:
            tv_services[net] += 1
            combined_services[net] += 1

    streaming = {
        "combined": _format_counter(combined_services, limit=8),
        "movies": _format_counter(movie_services, limit=5),
        "tv": _format_counter(tv_services, limit=5),
    }

    # Busiest weeks
    busiest_weeks = _compute_busiest_weeks(movies, tv_seasons, games, books, limit=3)

    # Movie posters (capped at 15)
    movie_posters, movie_posters_extra = _extract_movie_posters(movies, max_posters=max_posters)

    # YoY comparison (Full Year only)
    yoy = None
    if period.kind == 'year' and prior_year_total is not None and prior_year_total > 0:
        delta = total_items - prior_year_total
        yoy = {
            "prior_year": period.year - 1,
            "prior_total": prior_year_total,
            "delta": delta,
            "pct_change": round((delta / prior_year_total) * 100),
        }

    # Goals & target stars recap (Full Year only)
    goals_summary = None
    if period.kind == 'year' and (year_goal or target_goals):
        target_goals = target_goals or []
        cat_rows = []
        spec = [
            ("movie", "Movies", getattr(year_goal, 'movie_goal', 0) if year_goal else 0, totals["movie_new"], totals["movie"]),
            ("tv", "TV Seasons", getattr(year_goal, 'tv_goal', 0) if year_goal else 0, totals["tv_new"], totals["tv"]),
            ("game", "Games", getattr(year_goal, 'game_goal', 0) if year_goal else 0, totals["game_new"], totals["game"]),
            ("book", "Books", getattr(year_goal, 'book_goal', 0) if year_goal else 0, totals["book_new"], totals["book"]),
        ]
        for key, label, goal_val, new_cnt, all_cnt in spec:
            stars = sum(1 for tg in target_goals if tg.category == key and tg.is_completed)
            if goal_val and goal_val > 0:
                cat_rows.append({
                    "key": key,
                    "label": label,
                    "goal": goal_val,
                    "new_count": new_cnt,
                    "all_count": all_cnt,
                    "new_pct": min(100, round((new_cnt / goal_val) * 100)),
                    "all_pct": min(100, round((all_cnt / goal_val) * 100)),
                    "met_new": new_cnt >= goal_val,
                    "met_all": all_cnt >= goal_val,
                    "stars": min(3, stars),
                })

        completed_targets = [
            {"category": tg.category, "title": tg.title}
            for tg in target_goals
            if getattr(tg, 'is_completed', False)
        ]
        goals_summary = {
            "categories": cat_rows,
            "targets_total": len(target_goals),
            "targets_completed": len(completed_targets),
            "completed_targets": completed_targets,
        }

    narrative = _build_narrative(
        period=period,
        totals=totals,
        genres=genres,
        authors=authors,
        platforms=platforms,
        streaming=streaming,
        busiest_weeks=busiest_weeks,
        yoy=yoy,
        goals_summary=goals_summary,
    )

    return {
        "period": period,
        "totals": totals,
        "genres": genres,
        "authors": authors,
        "book_formats": book_formats,
        "platforms": platforms,
        "franchises": franchises,
        "streaming": streaming,
        "busiest_weeks": busiest_weeks,
        "movie_posters": movie_posters,
        "movie_posters_extra": movie_posters_extra,
        "yoy": yoy,
        "goals": goals_summary,
        "narrative": narrative,
    }


def list_available_periods(user_id, today=None):
    """Return available WrappedPeriod choices (full years + Q1-Q3 quarters) for a user, newest first."""
    from app import db
    from app.models import Movie, TVSeason, Game, Book

    today = today or date.today()
    years = set()
    for model, field in (
        (Movie, Movie.date_watched),
        (TVSeason, TVSeason.date_watched),
        (Game, Game.date_finished),
        (Book, Book.date_finished),
    ):
        rows = (
            db.session.query(db.extract('year', field))
            .filter(model.user_id == user_id, field.isnot(None))
            .distinct()
            .all()
        )
        years.update(int(r[0]) for r in rows if r[0] is not None)

    default_period = get_default_period(today)
    years.add(default_period.year)

    periods = []
    for yr in sorted(years, reverse=True):
        if yr < today.year:
            periods.append(parse_period(str(yr)))
            for q in (3, 2, 1):
                periods.append(parse_period(f"{yr}-q{q}"))
        elif yr == today.year:
            # Show completed quarters (and current quarter up to Q3)
            max_q = min(3, ((today.month - 1) // 3) + 1)
            for q in range(max_q, 0, -1):
                periods.append(parse_period(f"{yr}-q{q}"))
            periods.append(parse_period(str(yr)))

    return periods


def build_wrapped_report(user_id, period_str=None, today=None, max_posters=15):
    """Load user data from SQLAlchemy for the given period and build the Wrapped report."""
    from app import db
    from app.models import Movie, TVSeason, Game, Book, Goal, FutureMediaGoal

    period = parse_period(period_str) if period_str else get_default_period(today)
    start_d = period.start_date
    end_d = period.end_date

    movies = Movie.query.filter(
        Movie.user_id == user_id,
        Movie.date_watched.isnot(None),
        Movie.date_watched >= start_d,
        Movie.date_watched <= end_d,
    ).order_by(Movie.date_watched.asc()).all()

    tv_seasons = TVSeason.query.filter(
        TVSeason.user_id == user_id,
        TVSeason.date_watched.isnot(None),
        TVSeason.date_watched >= start_d,
        TVSeason.date_watched <= end_d,
    ).order_by(TVSeason.date_watched.asc()).all()

    games = Game.query.filter(
        Game.user_id == user_id,
        Game.date_finished.isnot(None),
        Game.date_finished >= start_d,
        Game.date_finished <= end_d,
    ).order_by(Game.date_finished.asc()).all()

    books = Book.query.filter(
        Book.user_id == user_id,
        Book.date_finished.isnot(None),
        Book.date_finished >= start_d,
        Book.date_finished <= end_d,
    ).order_by(Book.date_finished.asc()).all()

    prior_year_total = None
    year_goal = None
    target_goals = None

    if period.kind == 'year':
        prior_yr = period.year - 1
        prior_year_total = (
            Movie.query.filter(Movie.user_id == user_id, db.extract('year', Movie.date_watched) == prior_yr).count()
            + TVSeason.query.filter(TVSeason.user_id == user_id, db.extract('year', TVSeason.date_watched) == prior_yr).count()
            + Game.query.filter(Game.user_id == user_id, db.extract('year', Game.date_finished) == prior_yr).count()
            + Book.query.filter(Book.user_id == user_id, db.extract('year', Book.date_finished) == prior_yr).count()
        )
        year_goal = Goal.query.filter_by(user_id=user_id, year=period.year).first()
        target_goals = FutureMediaGoal.query.filter_by(user_id=user_id, year=period.year).all()

    return compute_wrapped_from_items(
        period=period,
        movies=movies,
        tv_seasons=tv_seasons,
        games=games,
        books=books,
        prior_year_total=prior_year_total,
        year_goal=year_goal,
        target_goals=target_goals,
        max_posters=max_posters,
    )
