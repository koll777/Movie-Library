const API_URL = "http://127.0.0.1:8000";
const TOKEN_KEY = "kinoteka_access_token";
const app = document.querySelector("#app");
const headerActions = document.querySelector("#header-actions");
const toastStack = document.querySelector("#toast-stack");
let currentRouteVersion = 0;
let catalogRequestVersion = 0;
let appInitialized = false;

const state = {
  token: localStorage.getItem(TOKEN_KEY),
  user: null,
  movies: [],
  genres: [],
  favorites: new Set(),
  ratings: [],
  catalog: { search: "", genre: "", year: "", minRating: "", sort: "recent", page: 1 },
};

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  if (response.status === 204) return null;
  let data = null;
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) {
    if (response.status === 401) {
      clearSession();
      throw new Error(data?.detail || "Сессия истекла. Войдите снова.");
    }
    throw new Error(data?.detail || "Не удалось выполнить запрос");
  }
  return data;
}

function toast(message, type = "success") {
  const item = document.createElement("div");
  item.className = `toast ${type}`;
  item.textContent = message;
  toastStack.append(item);
  setTimeout(() => item.remove(), 3500);
}

function clearSession() {
  state.token = null;
  state.user = null;
  state.favorites.clear();
  state.ratings = [];
  localStorage.removeItem(TOKEN_KEY);
  renderHeader();
}

function setToken(token) {
  state.token = token;
  localStorage.setItem(TOKEN_KEY, token);
  renderHeader();
}

function escapeHtml(value = "") {
  return String(value).replace(/[&<>"']/g, (char) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#039;" }[char]));
}

function showConfirmDialog({ title, message, confirmLabel = "Удалить", danger = true }) {
  return new Promise(resolve => {
    const dialog = document.createElement("dialog");
    dialog.className = "site-dialog confirm-dialog";
    dialog.innerHTML = `<form method="dialog" class="site-dialog-form">
      <header class="site-dialog-header"><h2>${escapeHtml(title)}</h2><button class="site-dialog-close" type="submit" value="cancel" aria-label="Закрыть">×</button></header>
      <div class="site-dialog-fields"><p class="confirm-message">${escapeHtml(message)}</p></div>
      <footer class="site-dialog-footer"><button class="button button-secondary" type="submit" value="cancel">Отмена</button><button class="button ${danger ? "button-danger" : "button-primary"}" type="submit" value="confirm">${escapeHtml(confirmLabel)}</button></footer>
    </form>`;
    dialog.addEventListener("close", () => {
      document.body.classList.remove("modal-open");
      const confirmed = dialog.returnValue === "confirm";
      dialog.remove();
      resolve(confirmed);
    }, { once: true });
    dialog.addEventListener("click", event => {
      if (event.target === dialog) dialog.close("cancel");
    });
    document.body.append(dialog);
    document.body.classList.add("modal-open");
    dialog.showModal();
  });
}

function showAdminInputDialog({ title, fields, submitLabel = "Сохранить" }) {
  return new Promise(resolve => {
    const dialog = document.createElement("dialog");
    dialog.className = "site-dialog";
    dialog.setAttribute("aria-labelledby", "site-dialog-title");
    dialog.innerHTML = `<form method="dialog" class="site-dialog-form" novalidate>
      <header class="site-dialog-header">
        <h2 id="site-dialog-title">${escapeHtml(title)}</h2>
        <button class="site-dialog-close" type="submit" value="cancel" aria-label="Закрыть">×</button>
      </header>
      <div class="site-dialog-fields">${fields.map(field => {
        const id = `site-dialog-${field.name}`;
        const label = `<label ${field.options ? `id="${id}-label"` : `for="${id}"`}>${escapeHtml(field.label)}</label>`;
        const control = field.options
          ? field.options.length
            ? `<div class="site-dialog-options" role="group" aria-labelledby="${id}-label">${field.options.map(option => `
                <label class="site-dialog-option">
                  <input type="checkbox" name="${escapeHtml(field.name)}" value="${escapeHtml(option.value)}" ${field.selectedValues?.includes(String(option.value)) ? "checked" : ""}>
                  <span>${escapeHtml(option.label)}</span>
                </label>`).join("")}</div>`
            : `<p class="site-dialog-empty">Сначала добавьте жанры в разделе «Жанры».</p>`
          : field.multiline
            ? `<textarea id="${id}" name="${escapeHtml(field.name)}" rows="${field.rows || 4}" ${field.required ? "required" : ""}>${escapeHtml(field.value || "")}</textarea>`
            : `<input id="${id}" name="${escapeHtml(field.name)}" type="${escapeHtml(field.type || "text")}" value="${escapeHtml(field.value || "")}" placeholder="${escapeHtml(field.placeholder || "")}" ${field.required ? "required" : ""} ${field.min ? `min="${field.min}"` : ""} ${field.max ? `max="${field.max}"` : ""}>`;
        return `<div class="site-dialog-field" data-dialog-field="${escapeHtml(field.name)}">
          ${label}
          ${control}
          <span class="site-dialog-error" aria-live="polite"></span>
        </div>`;
      }).join("")}</div>
      <footer class="site-dialog-footer">
        <button class="button button-secondary" type="submit" value="cancel">Отмена</button>
        <button class="button button-primary" type="submit" value="save">${escapeHtml(submitLabel)}</button>
      </footer>
    </form>`;

    const form = dialog.querySelector("form");
    form.addEventListener("submit", event => {
      if (event.submitter?.value !== "save") return;
      const invalid = [...form.querySelectorAll("input, textarea")].find(input =>
        (input.required && !input.value.trim()) || (input.value.trim() && !input.checkValidity())
      );
      if (!invalid) return;
      event.preventDefault();
      const field = invalid.closest(".site-dialog-field");
      field.classList.add("invalid");
      field.querySelector(".site-dialog-error").textContent = invalid.validity.valueMissing
        ? "Заполните это поле."
        : invalid.type === "email"
          ? "Введите корректный email."
          : invalid.type === "number"
            ? "Введите корректный год."
            : "Проверьте введённое значение.";
      invalid.focus();
    });
    form.addEventListener("input", event => {
      const field = event.target.closest(".site-dialog-field");
      if (field) {
        field.classList.remove("invalid");
        field.querySelector(".site-dialog-error").textContent = "";
      }
    });
    dialog.addEventListener("click", event => {
      if (event.target === dialog) dialog.close("cancel");
    });
    dialog.addEventListener("close", () => {
      let values = null;
      if (dialog.returnValue === "save") {
        const formData = new FormData(form);
        values = Object.fromEntries(formData.entries());
        for (const field of fields) {
          if (field.options) values[field.name] = formData.getAll(field.name);
        }
      }
      document.body.classList.remove("modal-open");
      dialog.remove();
      resolve(values);
    }, { once: true });

    document.body.append(dialog);
    document.body.classList.add("modal-open");
    dialog.showModal();
    dialog.querySelector("input, textarea")?.focus();
  });
}

function movieDialogFields(movie = {}, genres = []) {
  return [
    { name: "title", label: "Название фильма", value: movie.title, required: true },
    { name: "release_year", label: "Год выпуска", type: "number", value: movie.release_year || "", min: 1888, max: 2100, placeholder: "Например, 2024" },
    { name: "director", label: "Режиссёр", value: movie.director },
    { name: "description", label: "Описание", value: movie.description, multiline: true },
    { name: "poster_url", label: "URL постера", value: movie.poster_url, placeholder: "https://..." },
    { name: "omdb_lookup", label: "Оригинальное название или IMDb ID (необязательно)", value: movie.omdb_lookup, placeholder: "Например, The Odyssey или tt33764258" },
    {
      name: "genre_ids",
      label: "Жанры",
      options: genres.map(genre => ({ value: genre.id, label: genre.name })),
      selectedValues: movie.genres?.map(genre => String(genre.id)) || [],
    },
  ];
}

function moviePayload(values) {
  const year = String(values.release_year || "").trim();
  const director = String(values.director || "").trim();
  const description = String(values.description || "").trim();
  const poster = String(values.poster_url || "").trim();
  const genreIds = (Array.isArray(values.genre_ids) ? values.genre_ids : [])
    .map(value => Number(value))
    .filter(value => Number.isInteger(value) && value > 0);
  return {
    title: String(values.title).trim(),
    release_year: year ? Number(year) : null,
    director: director || null,
    description: description || null,
    poster_url: poster || null,
    omdb_lookup: String(values.omdb_lookup || "").trim() || null,
    genre_ids: genreIds,
  };
}

function posterFallback(movie) {
  return `<div class="poster-fallback"><span>${escapeHtml(movie.title)}</span><small>${movie.release_year || ""}</small></div>`;
}

function posterSource(value) {
  if (typeof value !== "string" || !value.trim()) return null;
  try {
    const url = new URL(value, window.location.href);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch (_) {
    return null;
  }
}

function formatExternalRating(movie) {
  const score = Number(movie.external_rating);
  if (movie.external_rating == null || !Number.isFinite(score)) return "—";
  return movie.external_rating_source === "Rotten Tomatoes"
    ? `${Math.round(score)}%`
    : `${score.toFixed(1)}/10`;
}

function posterMarkup(movie, interactive = true) {
  const isFavorite = state.favorites.has(movie.id);
  const posterUrl = posterSource(movie.poster_url);
  const image = posterUrl
    ? `<img class="poster-image" src="${escapeHtml(posterUrl)}" alt="Постер фильма «${escapeHtml(movie.title)}»" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.hidden=true;this.nextElementSibling.hidden=false"><span class="poster-fallback" hidden><span>${escapeHtml(movie.title)}</span><small>${movie.release_year || ""}</small></span>`
    : posterFallback(movie);
  const externalRating = Number.isFinite(Number(movie.external_rating)) && movie.external_rating != null
    ? `<div class="external-rating">★ ${formatExternalRating(movie)} <span>${escapeHtml(movie.external_rating_source || "Внешняя оценка")}</span></div>`
    : "";
  const userRating = Number.isFinite(Number(movie.average_rating)) && movie.average_rating != null
    ? `<div class="external-rating">★ ${Number(movie.average_rating).toFixed(1)}/10 <span>оценка пользователей${movie.ratings_count ? ` · ${movie.ratings_count}` : ""}</span></div>`
    : "";
  return `<article class="movie-card">
    <div class="poster-wrap">
      <div class="poster" ${interactive ? `data-open-movie="${movie.id}" role="button" tabindex="0" aria-label="Открыть фильм «${escapeHtml(movie.title)}»"` : ""}>
        ${image}
      </div>
      ${interactive ? `<button class="favorite-fab ${isFavorite ? "active" : ""}" type="button" data-favorite="${movie.id}" aria-label="${isFavorite ? "Убрать из избранного" : "Добавить в избранное"}: ${escapeHtml(movie.title)}" aria-pressed="${isFavorite}">
        <svg viewBox="0 0 24 24"><path d="M20.8 4.6a5.5 5.5 0 00-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 00-7.8 7.8l1.1 1.1L12 21l7.8-7.5 1.1-1.1a5.5 5.5 0 000-7.8z"/></svg>
      </button>` : ""}
    </div>
    <div class="movie-meta">
      <h3>${escapeHtml(movie.title)}</h3>
      <div class="movie-meta-row"><span>${escapeHtml(movie.genres?.map(g => g.name).join(" · ") || "Жанр не указан")}</span><span>${movie.release_year || "—"}</span></div>
      ${externalRating}${userRating}
    </div>
  </article>`;
}

function skeletonGrid(count = 10) {
  return `<div class="movie-grid">${Array.from({ length: count }, () => `<div class="skeleton skeleton-card"></div>`).join("")}</div>`;
}

function renderHeader() {
  if (state.token) {
    headerActions.innerHTML = `${state.user?.role === "admin" ? `<a class="button button-ghost" href="#/admin">Админка</a>` : ""}<a class="button button-ghost" href="#/profile">${escapeHtml(state.user?.username || "Профиль")}</a><button class="button button-secondary" type="button" data-action="logout">Выйти</button>`;
  } else {
    headerActions.innerHTML = `<a class="button button-ghost" href="#/login">Войти</a><a class="button button-primary" href="#/register">Создать аккаунт</a>`;
  }
  updateActiveNav();
}

function updateActiveNav() {
  const route = location.hash.replace("#", "") || "/";
  document.querySelectorAll("[data-nav]").forEach(link => {
    const active = link.dataset.nav === "/" ? route === "/" : route.startsWith(link.dataset.nav);
    link.classList.toggle("active", active);
  });
}

async function loadSession() {
  if (!state.token) return;
  try {
    state.user = await api("/users/me");
  } catch (error) {
    toast(error.message, "error");
  }
  renderHeader();
}

async function loadPrivateLists() {
  if (!state.token) return;
  try {
    const [favorites, ratings] = await Promise.all([api("/favorites"), api("/ratings")]);
    state.favorites = new Set(favorites.map(movie => movie.id));
    state.ratings = ratings;
  } catch (error) {
    if (state.token) toast(error.message, "error");
  }
}

async function toggleFavorite(movieId) {
  if (!state.token) {
    location.hash = "/login";
    toast("Для избранного нужно войти", "error");
    return;
  }
  try {
    if (state.favorites.has(movieId)) {
      await api(`/favorites/${movieId}`, { method: "DELETE" });
      state.favorites.delete(movieId);
      toast("Удалено из избранного");
    } else {
      await api("/favorites", { method: "POST", body: JSON.stringify({ movie_id: movieId }) });
      state.favorites.add(movieId);
      toast("Добавлено в избранное");
    }
  } catch (error) {
    toast(error.message, "error");
  }
  refreshVisibleFavoriteButtons();
  if (location.hash === "#/favorites") route();
}

function refreshVisibleFavoriteButtons() {
  document.querySelectorAll("[data-favorite]").forEach(button => {
    const id = Number(button.dataset.favorite);
    const active = state.favorites.has(id);
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
    button.setAttribute("aria-label", active ? "Убрать из избранного" : "Добавить в избранное");
  });
  document.querySelectorAll("[data-detail-favorite]").forEach(button => {
    const id = Number(button.dataset.detailFavorite);
    const active = state.favorites.has(id);
    button.textContent = active ? "В избранном" : "В избранное";
  });
}

async function loadAllMovies(routeVersion) {
  const movies = [];
  let offset = 0;
  const pageSize = 100;
  while (true) {
    const page = await api(`/movies?limit=${pageSize}&offset=${offset}`);
    if (!isCurrentRoute(routeVersion)) return null;
    movies.push(...page);
    if (page.length < pageSize) return movies;
    offset += page.length;
  }
}

function isCurrentRoute(version) {
  return version === currentRouteVersion;
}

async function homePage(routeVersion) {
  app.innerHTML = `<section class="container hero">
    <div class="hero-copy"><p class="eyebrow">Выбор Кинотеки</p><h1 id="featured-title">Твой личный <em>мир кино</em></h1><p class="hero-description" id="featured-meta">Находите истории по настроению, собирайте любимые фильмы и возвращайтесь к тем, которые остаются с вами.</p><div class="hero-actions"><a class="button button-primary" id="featured-link" href="#/catalog">Перейти к каталогу</a><a class="button button-secondary" href="#/catalog">Весь каталог</a></div></div>
    <div class="hero-art"><div class="hero-art-grid" id="hero-art-grid">${Array.from({length:3},()=>`<div class="skeleton poster"></div>`).join("")}</div></div>
  </section>
  <section class="container home-section"><div class="section-head"><h2>Популярное в Кинотеке</h2><a href="#/catalog">Весь каталог →</a></div><div id="popular-grid">${skeletonGrid(5)}</div></section>
  <section class="container home-section"><div class="section-head"><h2>Недавно добавленные</h2><a href="#/catalog">Весь каталог →</a></div><div id="recent-grid">${skeletonGrid(5)}</div></section>
  <section class="container home-section"><div class="section-head"><h2>Высокие оценки зрителей</h2><a href="#/catalog">Весь каталог →</a></div><div id="top-rated-grid">${skeletonGrid(5)}</div></section>`;
  try {
    const [popular, recent, topRated] = await Promise.all([
      api("/catalog?sort=popular&limit=5"),
      api("/catalog?sort=recent&limit=5"),
      api("/catalog?sort=rating&min_rating=1&limit=5"),
    ]);
    if (!isCurrentRoute(routeVersion)) return;
    const featured = popular.items[0] || recent.items[0];
    if (featured) {
      document.querySelector("#featured-title").textContent = featured.title;
      document.querySelector("#featured-meta").textContent = [
        featured.release_year,
        featured.genres?.map(genre => genre.name).join(" · "),
        featured.average_rating != null ? `Оценка зрителей ${Number(featured.average_rating).toFixed(1)}/10` : "",
      ].filter(Boolean).join(" · ");
      document.querySelector("#featured-link").href = `#/movies/${featured.id}`;
      document.querySelector("#featured-link").textContent = "Подробнее о фильме";
    }
    const art = recent.items.slice(0, 3);
    if (art.length) document.querySelector("#hero-art-grid").innerHTML = art.map(movie => posterMarkup(movie, true)).join("");
    const renderShelf = (items, title) => items.length
      ? `<div class="movie-grid">${items.map(movie => posterMarkup(movie)).join("")}</div>`
      : emptyMarkup(title, "Добавьте фильмы, чтобы наполнить эту подборку.");
    document.querySelector("#popular-grid").innerHTML = renderShelf(popular.items, "Пока нет популярных фильмов");
    document.querySelector("#recent-grid").innerHTML = renderShelf(recent.items, "Каталог пока пуст");
    document.querySelector("#top-rated-grid").innerHTML = renderShelf(topRated.items, "Пока нет оценённых фильмов");
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    for (const id of ["popular-grid", "recent-grid", "top-rated-grid"]) {
      document.querySelector(`#${id}`).innerHTML = emptyMarkup("Не удалось загрузить каталог", error.message);
    }
  }
}

async function catalogPage(routeVersion) {
  app.innerHTML = `<div class="container catalog-layout">
    <div class="catalog-header"><div><h1>Каталог фильмов</h1><p>Ищите и фильтруйте свою подборку.</p></div></div>
    <aside class="catalog-filters" aria-label="Фильтры каталога">
      <h2>Фильтры</h2><div class="filter-group"><span class="filter-group-title">Жанр</span><div class="filter-options" id="genre-options"></div></div>
      <div class="field"><label for="year-select">Год выпуска</label><input id="year-select" type="number" min="1888" max="2100" step="1" placeholder="Любой год" value="${escapeHtml(state.catalog.year)}"></div>
      <div class="field"><label for="rating-select">Минимальная оценка пользователей</label><select id="rating-select"><option value="">Любая оценка</option><option value="6">6+/10</option><option value="7">7+/10</option><option value="8">8+/10</option></select></div>
      <button class="button button-secondary" type="button" id="reset-catalog">Сбросить</button>
    </aside>
    <section class="catalog-results">
      <div class="catalog-toolbar"><div class="field search-field"><label class="visually-hidden" for="catalog-search">Поиск</label><input id="catalog-search" type="search" placeholder="Поиск по названию" value="${escapeHtml(state.catalog.search)}"></div><div class="field"><label class="visually-hidden" for="catalog-sort">Сортировка</label><select id="catalog-sort"><option value="recent">Недавно добавленные</option><option value="popular">Популярные</option><option value="rating">По оценке</option><option value="newest">По году выпуска</option><option value="title">По названию</option></select></div></div>
      <div class="results-count" id="results-count"></div><div id="catalog-grid">${skeletonGrid(10)}</div><div class="pagination" id="catalog-pagination"></div>
    </section>
  </div>`;

  try {
    const genres = await api("/genres");
    if (!isCurrentRoute(routeVersion)) return;
    state.genres = genres;
    const genreOptions = `<button class="chip ${!state.catalog.genre ? "active" : ""}" type="button" data-genre="">Все</button>` + genres.map(g => `<button class="chip ${state.catalog.genre===g.name ? "active" : ""}" type="button" data-genre="${escapeHtml(g.name)}">${escapeHtml(g.name)}</button>`).join("");
    document.querySelector("#genre-options").innerHTML = genreOptions;
    document.querySelector("#rating-select").value = state.catalog.minRating;
    document.querySelector("#catalog-sort").value = state.catalog.sort;
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    document.querySelector("#catalog-grid").innerHTML = emptyMarkup("Не удалось загрузить каталог", error.message);
    return;
  }
  renderCatalog(routeVersion);
}

async function renderCatalog(routeVersion = currentRouteVersion) {
  if (!document.querySelector("#catalog-grid")) return;
  const requestVersion = ++catalogRequestVersion;
  const pageSize = 12;
  const params = new URLSearchParams({
    limit: String(pageSize),
    offset: String((state.catalog.page - 1) * pageSize),
    sort: state.catalog.sort,
  });
  if (state.catalog.search.trim()) params.set("search", state.catalog.search.trim());
  if (state.catalog.genre) params.set("genre", state.catalog.genre);
  if (state.catalog.year) params.set("year", state.catalog.year);
  if (state.catalog.minRating) params.set("min_rating", state.catalog.minRating);

  document.querySelector("#results-count").textContent = "Загрузка каталога…";
  document.querySelector("#catalog-grid").innerHTML = skeletonGrid(pageSize);
  try {
    const result = await api(`/catalog?${params}`);
    if (!isCurrentRoute(routeVersion) || requestVersion !== catalogRequestVersion) return;
    state.movies = result.items;
    const pages = Math.max(1, Math.ceil(result.total / pageSize));
    if (state.catalog.page > pages) {
      state.catalog.page = pages;
      return renderCatalog(routeVersion);
    }
    document.querySelector("#results-count").textContent = `${result.total} ${result.total===1?"фильм":result.total<5?"фильма":"фильмов"}`;
    document.querySelector("#catalog-grid").innerHTML = result.items.length
      ? `<div class="movie-grid">${result.items.map(movie => posterMarkup(movie)).join("")}</div>`
      : emptyMarkup("Ничего не найдено", "Попробуйте изменить параметры поиска.");
    document.querySelector("#catalog-pagination").innerHTML = pages > 1
      ? `<button class="icon-button" type="button" data-page="${state.catalog.page-1}" ${state.catalog.page<=1?"disabled":""} aria-label="Предыдущая">‹</button><span>${state.catalog.page} / ${pages}</span><button class="icon-button" type="button" data-page="${state.catalog.page+1}" ${state.catalog.page>=pages?"disabled":""} aria-label="Следующая">›</button>`
      : "";
  } catch (error) {
    if (!isCurrentRoute(routeVersion) || requestVersion !== catalogRequestVersion) return;
    document.querySelector("#results-count").textContent = "";
    document.querySelector("#catalog-grid").innerHTML = emptyMarkup("Не удалось загрузить каталог", error.message);
    document.querySelector("#catalog-pagination").innerHTML = "";
  }
}

function emptyMarkup(title, text = "Вернитесь к каталогу и выберите фильм.") {
  return `<div class="empty-state"><h2>${escapeHtml(title)}</h2><p>${escapeHtml(text)}</p><a class="button button-primary" href="#/catalog">Перейти в каталог</a></div>`;
}

async function detailPage(id, routeVersion) {
  app.innerHTML = `<div class="detail-hero"><div class="container">${skeletonGrid(1)}</div></div>`;
  try {
    const movie = await api(`/movies/${id}`);
    if (!isCurrentRoute(routeVersion)) return;
    const existing = state.ratings.find(r => r.movie_id === movie.id);
    app.innerHTML = `<section class="detail-hero"><div class="container detail-layout">
      ${posterMarkup(movie, false)}
      <div class="detail-copy"><p class="eyebrow">Фильм</p><h1>${escapeHtml(movie.title)}</h1>
      <div class="detail-meta"><span>${movie.release_year || "Год не указан"}</span><span>${escapeHtml(movie.director || "Режиссёр не указан")}</span></div>
      <p class="detail-description">${escapeHtml(movie.description || "Описание к этому фильму пока не добавлено.")}</p>
      <div class="genre-tags">${movie.genres.map(g=>`<span>${escapeHtml(g.name)}</span>`).join("")}</div>
      ${movie.average_rating != null ? `<p class="external-rating detail-external-rating">★ ${Number(movie.average_rating).toFixed(1)}/10 <span>оценка пользователей · ${movie.ratings_count || 0}</span></p>` : ""}
      ${movie.external_rating != null ? `<p class="external-rating detail-external-rating">★ ${formatExternalRating(movie)} <span>${escapeHtml(movie.external_rating_source || "Внешняя оценка")}${movie.external_rating_votes ? ` · ${escapeHtml(movie.external_rating_votes)} голосов` : ""}</span>${movie.external_rating_url ? ` · <a href="${escapeHtml(movie.external_rating_url)}" target="_blank" rel="noopener noreferrer">Источник</a>` : ""}</p>` : ""}
      <div class="detail-actions"><button class="button ${state.favorites.has(movie.id)?"button-primary":"button-secondary"}" type="button" data-detail-favorite="${movie.id}">${state.favorites.has(movie.id)?"В избранном":"В избранное"}</button></div>
      ${state.token ? `<div class="rating-panel"><div class="rating-panel-label">${existing ? `Ваша оценка: ${existing.score}/10` : "Оцените фильм"}</div><div class="rating-control" id="rating-control">${Array.from({length:10},(_,i)=>`<button type="button" class="${existing?.score===i+1?"active":""}" data-score="${i+1}" aria-label="Оценка ${i+1}">${i+1}</button>`).join("")}</div>${existing?`<button class="button button-danger" type="button" id="delete-rating" data-rating-id="${existing.id}" style="margin-top:10px">Удалить оценку</button>`:""}</div>` : `<p class="detail-description"><a class="button button-secondary" href="#/login">Войдите, чтобы оценить</a></p>`}
      </div></div></section>`;
    const similar = await api(`/movies/${movie.id}/similar`);
    if (!isCurrentRoute(routeVersion)) return;
    app.insertAdjacentHTML("beforeend", `<section class="container home-section"><div class="section-head"><h2>Похожие фильмы</h2><a href="#/catalog">Весь каталог →</a></div>${similar.length ? `<div class="movie-grid">${similar.map(item => posterMarkup(item)).join("")}</div>` : `<p class="admin-hint">Подобные фильмы появятся после добавления новых жанров.</p>`}</section>`);
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    app.innerHTML = `<div class="container" style="padding:48px 0">${emptyMarkup("Фильм не найден", error.message)}</div>`;
  }
}

async function authPage(mode) {
  const register = mode === "register";
  app.innerHTML = `<div class="auth-page"><div class="auth-card"><p class="eyebrow">${register?"Новая коллекция":"Welcome back"}</p><h1>${register?"Создать аккаунт":"Войти"}</h1><p>${register?"Собирайте избранное и оценивайте фильмы.":"Продолжите собирать свой мир кино."}</p>
  <form class="auth-form" id="auth-form" novalidate>${register?`<div class="field" data-field="username"><label for="username">Имя пользователя</label><input id="username" name="username" minlength="3" maxlength="50" autocomplete="username" required><div class="field-error"></div></div>`:""}
  <div class="field" data-field="email"><label for="email">Email</label><input id="email" name="email" type="email" autocomplete="email" placeholder="name@example.com" required><div class="field-error"></div></div>
  <div class="field" data-field="password"><label for="password">Пароль</label><div class="password-field"><input id="password" name="password" type="password" minlength="8" maxlength="128" autocomplete="${register?"new-password":"current-password"}" required><button class="password-toggle" type="button" data-password-toggle aria-label="Показать пароль">Показать</button></div><div class="field-error">${register?"От 8 до 128 символов":" "}</div></div>
  <button class="button button-primary button-wide" type="submit">${register?"Зарегистрироваться":"Войти"}</button></form><p class="auth-switch">${register?"Уже есть аккаунт?":"Впервые у нас?"} <a href="#/${register?"login":"register"}">${register?"Войти":"Создать аккаунт"}</a></p></div></div>`;
}

async function favoritesPage(routeVersion) {
  if (!state.token) { app.innerHTML = emptyMarkup("Нужен вход", "Войдите, чтобы увидеть избранное."); return; }
  app.innerHTML = `<div class="container" style="padding:48px 0 72px"><div class="section-head"><h1 style="margin:0;font-family:var(--font-display);font-size:36px">Избранное</h1></div><div id="favorites-grid">${skeletonGrid(5)}</div></div>`;
  try {
    const movies = await api("/favorites");
    if (!isCurrentRoute(routeVersion)) return;
    state.favorites = new Set(movies.map(m=>m.id));
    document.querySelector("#favorites-grid").innerHTML = movies.length ? `<div class="movie-grid">${movies.map(movie => posterMarkup(movie)).join("")}</div>` : emptyMarkup("Избранное пусто");
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    document.querySelector("#favorites-grid").innerHTML = emptyMarkup("Не удалось загрузить избранное", error.message);
  }
}

async function ratingsPage(routeVersion) {
  if (!state.token) { app.innerHTML = `<div class="container" style="padding:48px 0">${emptyMarkup("Нужен вход", "Войдите, чтобы увидеть оценки.")}</div>`; return; }
  app.innerHTML = `<div class="container" style="padding:48px 0 72px"><div class="section-head"><h1 style="margin:0;font-family:var(--font-display);font-size:36px">Мои оценки</h1></div>${skeletonGrid(5)}</div>`;
  try {
    const ratings = await api("/ratings");
    if (!isCurrentRoute(routeVersion)) return;
    state.ratings = ratings;
    const movies = await loadAllMovies(routeVersion);
    if (!isCurrentRoute(routeVersion)) return;
    const rated = ratings.map(r => ({...movies.find(m=>m.id===r.movie_id), _rating:r})).filter(m=>m.id);
    app.innerHTML = `<div class="container" style="padding:48px 0 72px"><div class="section-head"><h1 style="margin:0;font-family:var(--font-display);font-size:36px">Мои оценки</h1></div>${rated.length?`<div class="movie-grid">${rated.map(movie=>`<div>${posterMarkup(movie).replace("</article>",`<div class="rating-panel-label" style="margin-top:8px">Моя оценка: ${movie._rating.score}/10</div></article>`)}</div>`).join("")}`:emptyMarkup("Оценок пока нет","Оцените фильмы на их страницах.")}</div>`;
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    app.innerHTML = `<div class="container" style="padding:48px 0">${emptyMarkup("Не удалось загрузить оценки",error.message)}</div>`;
  }
}

async function profilePage(routeVersion) {
  if (!state.token) { location.hash = "/login"; return; }
  app.innerHTML = `<div class="container profile-layout">
    <aside class="profile-card"><div class="profile-avatar" id="profile-avatar">?</div><h1 id="profile-name">Загрузка...</h1><p id="profile-email"></p><div class="profile-stats" id="profile-stats"></div><button class="button button-danger" type="button" data-action="logout">Выйти из аккаунта</button></aside>
    <section class="profile-settings">
      <article class="password-card"><h2>Личные данные</h2><form class="password-form" id="profile-form" novalidate><div class="field"><label for="profile-username">Имя пользователя</label><input id="profile-username" name="username" minlength="3" maxlength="50" required><div class="field-error"></div></div><div class="field"><label for="profile-email">Email</label><input id="profile-email" name="email" type="email" required><div class="field-error"></div></div><button class="button button-primary" type="submit">Сохранить данные</button></form></article>
      <article class="password-card"><h2>Смена пароля</h2><form class="password-form" id="password-form" novalidate><div class="field"><label for="current-password">Текущий пароль</label><input id="current-password" name="current_password" type="password" minlength="1" required><div class="field-error"></div></div><div class="field"><label for="new-password">Новый пароль</label><input id="new-password" name="new_password" type="password" minlength="8" maxlength="128" required><div class="field-error"></div></div><button class="button button-primary" type="submit">Изменить пароль</button></form></article>
    </section>
  </div>`;
  try {
    const [user, stats] = await Promise.all([api("/users/me"), api("/users/me/stats")]);
    if (!isCurrentRoute(routeVersion)) return;
    state.user = user;
    document.querySelector("#profile-name").textContent = state.user.username;
    document.querySelector("#profile-email").textContent = state.user.email;
    document.querySelector("#profile-avatar").textContent = state.user.username.charAt(0).toUpper?.() || state.user.username.charAt(0);
    document.querySelector("#profile-username").value = state.user.username;
    document.querySelector("#profile-email").value = state.user.email;
    document.querySelector("#profile-stats").innerHTML = `<div><strong>${stats.ratings_count}</strong><span>Оценок</span></div><div><strong>${stats.favorites_count}</strong><span>Избранных</span></div><div><strong>${stats.average_rating ?? "—"}</strong><span>Средняя оценка</span></div>`;
  } catch (error) {
    if (isCurrentRoute(routeVersion)) toast(error.message, "error");
  }
}


async function adminPage(section = "dashboard", routeVersion = currentRouteVersion) {
  if (!state.token) { location.hash = "/login"; return; }
  try {
    state.user = state.user || await api("/users/me");
    if (!isCurrentRoute(routeVersion)) return;
    if (state.user.role !== "admin") {
      app.innerHTML = `<div class="container admin-shell"><h1>Доступ запрещён</h1><p>Раздел доступен только администраторам.</p></div>`;
      return;
    }
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    app.innerHTML = `<div class="container admin-shell"><h1>Не удалось проверить права</h1><p>${escapeHtml(error.message)}</p></div>`;
    return;
  }
  const tabs = [
    ["dashboard","Обзор"],["users","Пользователи"],["movies","Фильмы"],
    ["genres","Жанры"],["ratings","Оценки"],["favorites","Избранное"],
    ["analytics","Аналитика"],["audit-logs","Журнал"],["sync","Синхронизация"]
  ];
  app.innerHTML = `<section class="container admin-shell">
    <div class="admin-heading"><div><p class="eyebrow">Управление платформой</p><h1>Админ-панель</h1><p>Контроль каталога, пользователей и активности.</p></div>
    <button class="button button-secondary" data-admin-refresh>Обновить</button></div>
    <nav class="admin-tabs">${tabs.map(([key,label])=>`<button type="button" class="${section===key?"active":""}" data-admin-tab="${key}">${label}</button>`).join("")}</nav>
    <div id="admin-content"><div class="admin-loading">Загрузка данных…</div></div>
  </section>`;
  await loadAdminSection(section, routeVersion);
}

async function loadAdminSection(section, routeVersion) {
  const host = document.querySelector("#admin-content");
  if (!host) return;
  host.innerHTML = `<div class="admin-loading">Загрузка данных…</div>`;
  try {
    if (section === "dashboard") {
      const d = await api("/admin/dashboard");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-stat-grid">${[
        ["Пользователи",d.users],["Администраторы",d.admins],["Активные",d.active_users],
        ["Заблокированы",d.blocked_users],["Фильмы",d.movies],["Жанры",d.genres],
        ["Оценки",d.ratings],["Избранное",d.favorites]
      ].map(([label,value])=>`<article class="admin-stat"><span>${label}</span><strong>${value}</strong></article>`).join("")}</div>
      <div class="admin-panels">
        <article class="admin-panel"><h2>Популярные фильмы</h2>${adminRows(d.popular_movies||[],x=>`<span>${escapeHtml(x.title)}</span><b>${x.ratings_count} оценок</b>`)}</article>
        <article class="admin-panel"><h2>Лучшие по оценкам</h2>${adminRows(d.top_rated_movies||[],x=>`<span>${escapeHtml(x.title)}</span><b>${x.average_rating}/10 · ${x.ratings_count}</b>`)}</article>
        <article class="admin-panel"><h2>Недавно зарегистрировались</h2>${adminRows(d.recent_users||[],x=>`<span>${escapeHtml(x.username||x.email)}</span><b>${new Date(x.created_at).toLocaleDateString("ru-RU")}</b>`)}</article>
        <article class="admin-panel"><h2>Последние действия</h2>${adminRows(d.recent_actions||[],x=>`<span>${escapeHtml(x.action)} · ${escapeHtml(x.entity_type)}</span><b>${x.entity_id??"—"}</b>`)}</article>
      </div>
      ${d.movies_by_year?.length ? `<article class="admin-panel admin-chart"><h2>Рост каталога по годам</h2><div class="chart-bars">${d.movies_by_year.map(item=>{const max=Math.max(...d.movies_by_year.map(x=>x.count));return `<div class="chart-bar"><span>${item.year}</span><i style="--bar-height:${Math.max(8,Math.round(item.count/max*100))}%"></i><b>${item.count}</b></div>`}).join("")}</div></article>` : ""}`;
      return;
    }
    if (section === "users") {
      const data = await api("/admin/users?page=1&size=100");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-toolbar"><input id="admin-search" placeholder="Поиск по имени или email"><select id="admin-role"><option value="">Все роли</option><option value="user">Пользователи</option><option value="admin">Администраторы</option></select><select id="admin-status"><option value="">Любой статус</option><option value="active">Активные</option><option value="blocked">Заблокированные</option></select></div><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Пользователь</th><th>Роль</th><th>Статус</th><th>Регистрация</th><th>Действия</th></tr></thead><tbody>${data.items.map(u=>`<tr data-admin-user="${u.id}" data-search="${escapeHtml((u.username||"")+" "+u.email).toLowerCase()}" data-role="${u.role}" data-status="${u.is_active?"active":"blocked"}"><td>${u.id}</td><td><b>${escapeHtml(u.username||"Без имени")}</b><small>${escapeHtml(u.email)}</small></td><td>${u.role}</td><td><span class="admin-status ${u.is_active?"is-active":"is-blocked"}">${u.is_active?"Активен":"Заблокирован"}</span></td><td>${new Date(u.created_at).toLocaleDateString("ru-RU")}</td><td class="admin-actions"><button data-user-view="${u.id}">Профиль</button><button data-user-edit="${u.id}">Изменить</button><button data-user-role="${u.id}" data-role="${u.role}">${u.role==="admin"?"Снять админа":"Сделать админом"}</button><button data-user-status="${u.id}" data-active="${u.is_active}">${u.is_active?"Заблокировать":"Разблокировать"}</button><button class="danger" data-user-delete="${u.id}">Удалить</button></td></tr>`).join("")}</tbody></table></div>`;
      host.querySelectorAll(`tr[data-admin-user="${state.user.id}"] [data-user-role], tr[data-admin-user="${state.user.id}"] [data-user-status], tr[data-admin-user="${state.user.id}"] [data-user-delete]`).forEach(button => {
        button.disabled = true;
        button.title = "Нельзя менять собственную роль, блокировать или удалять себя";
      });
      return;
    }
    if (section === "movies") {
      const data = await api("/admin/movies?page=1&size=100");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-toolbar"><input id="admin-search" placeholder="Найти фильм"><button class="button button-primary" data-movie-create>Добавить фильм</button><button class="button button-secondary" data-rating-sync>Обновить оценки и постеры</button></div><p class="admin-hint">IMDb-оценки и постеры запрашиваются через OMDb API. Для переведённых названий укажите оригинальное название или IMDb ID в форме фильма. Ключ можно добавить при запуске установщика или вручную в корневой .env как OMDB_API_KEY.</p><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Фильм</th><th>Год</th><th>Жанры</th><th>Оценка пользователей</th><th>Внешняя оценка</th><th>Постер</th><th>Действия</th></tr></thead><tbody>${data.items.map(m=>`<tr data-search="${escapeHtml(m.title.toLowerCase())}"><td><b>${escapeHtml(m.title)}</b><small>ID: ${m.id} · ${escapeHtml(m.director||"Режиссёр не указан")}</small></td><td>${m.release_year||"—"}</td><td>${escapeHtml(m.genres.map(g=>g.name).join(", ")||"—")}</td><td>${m.average_rating??"—"} (${m.ratings_count})</td><td>${formatExternalRating(m)}${m.external_rating_source?` <small>${escapeHtml(m.external_rating_source)}</small>`:""}</td><td>${posterSource(m.poster_url)?"Есть":"Нет"}</td><td class="admin-actions"><button data-movie-edit="${m.id}">Изменить</button><button data-movie-sync="${m.id}">Обновить оценку и постер</button><button class="danger" data-movie-delete="${m.id}">Удалить</button></td></tr>`).join("")}</tbody></table></div>`;
      return;
    }
    if (section === "genres") {
      const genres = await api("/admin/genres");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-toolbar"><button class="button button-primary" data-genre-create>Добавить жанр</button></div><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Название</th><th>Фильмов</th><th>Действия</th></tr></thead><tbody>${genres.map(g=>`<tr><td>${g.id}</td><td>${escapeHtml(g.name)}</td><td>${g.movies_count}</td><td class="admin-actions"><button data-genre-edit="${g.id}" data-name="${escapeHtml(g.name)}">Изменить</button><button class="danger" data-genre-delete="${g.id}">Удалить</button></td></tr>`).join("")}</tbody></table></div>`;
      return;
    }
    if (section === "ratings") {
      const data = await api("/admin/ratings?page=1&size=100");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-toolbar"><input id="rating-admin-search" placeholder="Поиск по фильму или пользователю"><select id="rating-admin-score"><option value="">Любая оценка</option>${Array.from({length:10},(_,i)=>`<option value="${i+1}">${i+1}/10</option>`).join("")}</select><select id="rating-admin-sort"><option value="desc">Сначала новые</option><option value="asc">Сначала старые</option></select></div><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Пользователь</th><th>Фильм</th><th>Оценка</th><th>Дата</th><th></th></tr></thead><tbody>${data.items.map(r=>`<tr data-rating-row data-search="${escapeHtml((r.user.username||r.user.email)+" "+r.movie.title).toLowerCase()} " data-score="${r.score}" data-created="${r.created_at}"><td>${r.id}</td><td>${escapeHtml(r.user.username||r.user.email)}</td><td>${escapeHtml(r.movie.title)}</td><td><b>${r.score}/10</b></td><td>${new Date(r.created_at).toLocaleString("ru-RU")}</td><td><button class="danger" data-rating-delete="${r.id}">Удалить</button></td></tr>`).join("")}</tbody></table></div>`;
      return;
    }
    if (section === "favorites") {
      const data = await api("/admin/favorites?page=1&size=100");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>ID</th><th>Пользователь</th><th>Фильм</th><th>Добавлено</th></tr></thead><tbody>${data.items.map(f=>`<tr><td>${f.id}</td><td>${escapeHtml(f.user.username||f.user.email)}</td><td>${escapeHtml(f.movie.title)}</td><td>${new Date(f.created_at).toLocaleString("ru-RU")}</td></tr>`).join("")}</tbody></table></div>`;
      return;
    }
    if (section === "analytics") {
      const [roles, years, genres, distribution] = await Promise.all([
        api("/admin/analytics/roles"),api("/admin/analytics/movies-by-year"),
        api("/admin/analytics/movies-by-genre"),api("/admin/analytics/rating-distribution")
      ]);
      if (!isCurrentRoute(routeVersion)) return;
      const panel=(title,rows,render)=>`<article class="admin-panel"><h2>${title}</h2>${adminRows(rows,render)}</article>`;
      host.innerHTML = `<div class="admin-panels">${panel("Пользователи по ролям",roles,x=>`<span>${escapeHtml(x.role)}</span><b>${x.count}</b>`)}${panel("Фильмы по годам",years,x=>`<span>${x.year}</span><b>${x.count}</b>`)}${panel("Фильмы по жанрам",genres,x=>`<span>${escapeHtml(x.genre)}</span><b>${x.count}</b>`)}${panel("Распределение оценок",distribution,x=>`<span>${x.score}/10</span><b>${x.count}</b>`)}</div>`;
      return;
    }
    if (section === "audit-logs") {
      const data = await api("/admin/audit-logs?page=1&size=100");
      if (!isCurrentRoute(routeVersion)) return;
      host.innerHTML = `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Дата</th><th>Администратор</th><th>Действие</th><th>Объект</th><th>ID</th><th>Детали</th></tr></thead><tbody>${data.items.map(l=>`<tr><td>${new Date(l.created_at).toLocaleString("ru-RU")}</td><td>${escapeHtml(l.admin?.username||"Удалён")}</td><td>${escapeHtml(l.action)}</td><td>${escapeHtml(l.entity_type)}</td><td>${l.entity_id??"—"}</td><td>${escapeHtml(l.details||"—")}</td></tr>`).join("")}</tbody></table></div>`;
      return;
    }
    if (section === "sync") {
      const status = await api("/admin/rating-sync/status");
      if (!isCurrentRoute(routeVersion)) return;
      const latest = status.latest;
      host.innerHTML = `<div class="admin-toolbar"><button class="button button-primary" type="button" data-rating-sync ${status.running?"disabled":""}>${status.running?"Синхронизация выполняется…":"Запустить синхронизацию"}</button></div>
        ${latest ? `<div class="admin-stat-grid">
          <article class="admin-stat"><span>Обработано</span><strong>${latest.checked}</strong></article>
          <article class="admin-stat"><span>Обновлено</span><strong>${latest.updated}</strong></article>
          <article class="admin-stat"><span>Не найдено</span><strong>${latest.not_found}</strong></article>
          <article class="admin-stat"><span>Ошибок</span><strong>${latest.errors}</strong></article>
        </div><article class="admin-panel" style="margin-top:16px"><h2>Последняя синхронизация</h2><p class="admin-hint">${latest.status === "completed" ? "Завершена" : "Выполняется или завершилась с ошибкой"} · ${latest.finished_at ? new Date(latest.finished_at).toLocaleString("ru-RU") : new Date(latest.started_at).toLocaleString("ru-RU")}</p></article>`
        : `<div class="empty-state"><h2>Синхронизация ещё не запускалась</h2><p>Нажмите кнопку выше для обновления внешних рейтингов и постеров через OMDb.</p></div>`}`;
      return;
    }
  } catch (error) {
    if (!isCurrentRoute(routeVersion)) return;
    host.innerHTML = `<div class="admin-error"><b>Не удалось загрузить раздел</b><p>${escapeHtml(error.message)}</p><button class="button button-secondary" data-admin-refresh>Повторить</button></div>`;
  }
}

function adminRows(rows, render) {
  return rows.length ? `<ul class="admin-row-list">${rows.map(item=>`<li>${render(item)}</li>`).join("")}</ul>` : `<p class="admin-hint">Пока нет данных.</p>`;
}

async function adminAction(action, successMessage, section) {
  try { await action(); toast(successMessage); await adminPage(section); }
  catch (error) { toast(error.message,"error"); }
}

async function syncExternalRatings(action) {
  try {
    const result = await api(action, { method: "POST" });
    if (action === "/admin/ratings/sync") {
      const failures = result.errors || [];
      const summary = `Проверено: ${result.checked}, обновлено: ${result.updated}, не найдено: ${result.not_found}`;
      await adminPage("movies");
      toast(summary, failures.length ? "error" : "success");
      if (failures.length) toast(failures[0].error || "Не удалось обновить некоторые фильмы", "error");
      return;
    }
    await adminPage("movies");
    toast(result.external_rating != null
      ? `Оценка ${formatExternalRating(result)} и постер обновлены`
      : "Данные фильма обновлены");
  } catch (error) {
    toast(error.message, "error");
  }
}


async function route() {
  if (!appInitialized) return;
  const routeVersion = ++currentRouteVersion;
  clearTimeout(window.catalogTimer);
  const path = (location.hash.replace("#", "") || "/").split("?")[0];
  updateActiveNav();
  window.scrollTo({top:0,behavior:"instant"});
  if (path === "/") return homePage(routeVersion);
  if (path === "/catalog") return catalogPage(routeVersion);
  if (path === "/login") return authPage("login");
  if (path === "/register") return authPage("register");
  if (path === "/favorites") return favoritesPage(routeVersion);
  if (path === "/ratings") return ratingsPage(routeVersion);
  if (path === "/profile") return profilePage(routeVersion);
  if (path === "/admin" || path.startsWith("/admin/")) return adminPage(path.split("/")[2] || "dashboard", routeVersion);
  if (path.startsWith("/movies/")) return detailPage(path.split("/")[2], routeVersion);
  app.innerHTML = `<div class="container" style="padding:48px 0">${emptyMarkup("Страница не найдена")}</div>`;
}

document.addEventListener("click", async event => {
  const adminTab = event.target.closest("[data-admin-tab]");
  if (adminTab) { location.hash = `/admin/${adminTab.dataset.adminTab}`; return; }
  if (event.target.closest("[data-admin-refresh]")) { return adminPage((location.hash.split("/")[2] || "dashboard")); }
  if (event.target.closest("[data-user-view]")) {
    const id = event.target.closest("[data-user-view]").dataset.userView;
    try {
      const user = await api(`/admin/users/${id}`);
      const ratings = user.recent_ratings?.map(item => `${item.movie_title}: ${item.score}/10`).join("\n") || "Оценок нет";
      const favorites = user.recent_favorites?.map(item => item.movie_title).join("\n") || "Избранное пусто";
      await showConfirmDialog({
        title: `Профиль: ${user.username || user.email}`,
        message: `Email: ${user.email}\nРоль: ${user.role === "admin" ? "Администратор" : "Пользователь"}\nСтатус: ${user.is_active ? "Активен" : "Заблокирован"}\nОценок: ${user.ratings_count} · Избранного: ${user.favorites_count}\n\nНедавние оценки:\n${ratings}\n\nИзбранное:\n${favorites}`,
        confirmLabel: "Закрыть",
      });
    } catch (error) { toast(error.message, "error"); }
  }
  if (event.target.closest("[data-user-edit]")) {
    const id=event.target.closest("[data-user-edit]").dataset.userEdit;
    try {
      const user=await api(`/admin/users/${id}`);
      const values = await showAdminInputDialog({
        title: "Изменить пользователя",
        fields: [
          { name: "username", label: "Имя пользователя", value: user.username || "", required: true },
          { name: "email", label: "Email", type: "email", value: user.email || "", required: true },
        ],
      });
      if (!values) return;
      return adminAction(()=>api(`/admin/users/${id}`,{method:"PATCH",body:JSON.stringify({username:values.username.trim(),email:values.email.trim()})}),"Данные пользователя обновлены","users");
    } catch(error) { toast(error.message,"error"); }
  }
  if (event.target.closest("[data-user-role]")) {
    const b=event.target.closest("[data-user-role]"), id=b.dataset.userRole;
    return adminAction(()=>api(`/admin/users/${id}/role`,{method:"PATCH",body:JSON.stringify({role:b.dataset.role==="admin"?"user":"admin"})}),"Роль обновлена","users");
  }
  if (event.target.closest("[data-user-status]")) {
    const b=event.target.closest("[data-user-status]"), id=b.dataset.userStatus;
    return adminAction(()=>api(`/admin/users/${id}/status`,{method:"PATCH",body:JSON.stringify({is_active:b.dataset.active!=="true"})}),"Статус обновлён","users");
  }
  if (event.target.closest("[data-user-delete]")) {
    const id=event.target.closest("[data-user-delete]").dataset.userDelete;
    const confirmed = await showConfirmDialog({title:"Удалить пользователя?", message:"Пользователь и его оценки и избранное будут удалены. Это действие необратимо.", confirmLabel:"Удалить пользователя"});
    if(confirmed) return adminAction(()=>api(`/admin/users/${id}`,{method:"DELETE"}),"Пользователь удалён","users");
  }
  if (event.target.closest("[data-movie-create]")) {
    try {
      const genres = await api("/admin/genres");
      const values = await showAdminInputDialog({
        title: "Добавить фильм",
        fields: movieDialogFields({}, genres),
        submitLabel: "Добавить фильм",
      });
      if (!values) return;
      return await adminAction(()=>api("/admin/movies",{method:"POST",body:JSON.stringify(moviePayload(values))}),"Фильм добавлен","movies");
    } catch (error) { toast(error.message,"error"); }
  }
  if (event.target.closest("[data-movie-edit]")) {
    const id=event.target.closest("[data-movie-edit]").dataset.movieEdit;
    try {
      const [movie, genres] = await Promise.all([
        api(`/admin/movies/${id}`),
        api("/admin/genres"),
      ]);
      const values = await showAdminInputDialog({
        title: "Изменить фильм",
        fields: movieDialogFields(movie, genres),
      });
      if (!values) return;
      return adminAction(()=>api(`/admin/movies/${id}`,{method:"PUT",body:JSON.stringify(moviePayload(values))}),"Фильм обновлён","movies");
    } catch(error) { toast(error.message,"error"); }
  }
  if (event.target.closest("[data-movie-delete]")) {
    const id=event.target.closest("[data-movie-delete]").dataset.movieDelete;
    const confirmed = await showConfirmDialog({title:"Удалить фильм?", message:"Будут удалены сам фильм, его оценки и записи в избранном.", confirmLabel:"Удалить фильм"});
    if(confirmed) return adminAction(()=>api(`/admin/movies/${id}`,{method:"DELETE"}),"Фильм удалён","movies");
  }
  if (event.target.closest("[data-genre-create]")) {
    const values = await showAdminInputDialog({
      title: "Добавить жанр",
      fields: [{ name: "name", label: "Название жанра", required: true }],
      submitLabel: "Добавить жанр",
    });
    if (!values) return;
    return adminAction(()=>api("/admin/genres",{method:"POST",body:JSON.stringify({name:values.name.trim()})}),"Жанр добавлен","genres");
  }
  if (event.target.closest("[data-genre-edit]")) {
    const button=event.target.closest("[data-genre-edit]");
    const values = await showAdminInputDialog({
      title: "Изменить жанр",
      fields: [{ name: "name", label: "Название жанра", value: button.dataset.name, required: true }],
    });
    if (!values) return;
    return adminAction(()=>api(`/admin/genres/${button.dataset.genreEdit}`,{method:"PUT",body:JSON.stringify({name:values.name.trim()})}),"Жанр изменён","genres");
  }
  if (event.target.closest("[data-genre-delete]")) {
    const id=event.target.closest("[data-genre-delete]").dataset.genreDelete;
    const confirmed = await showConfirmDialog({title:"Удалить жанр?", message:"Удаление возможно только если жанр не используется фильмами.", confirmLabel:"Удалить жанр"});
    if(confirmed) return adminAction(()=>api(`/admin/genres/${id}`,{method:"DELETE"}),"Жанр удалён","genres");
  }
  if (event.target.closest("[data-rating-delete]")) {
    const id=event.target.closest("[data-rating-delete]").dataset.ratingDelete;
    const confirmed = await showConfirmDialog({title:"Удалить оценку?", message:"Оценка пользователя будет удалена без возможности восстановления.", confirmLabel:"Удалить оценку"});
    if(confirmed) return adminAction(()=>api(`/admin/ratings/${id}`,{method:"DELETE"}),"Оценка удалена","ratings");
  }
  if (event.target.closest("[data-rating-sync]")) {
    return syncExternalRatings("/admin/ratings/sync");
  }
  if (event.target.closest("[data-movie-sync]")) {
    const id=event.target.closest("[data-movie-sync]").dataset.movieSync;
    return syncExternalRatings(`/admin/movies/${id}/sync-rating`);
  }
  const favoriteButton = event.target.closest("[data-favorite]");
  if (favoriteButton) { event.stopPropagation(); await toggleFavorite(Number(favoriteButton.dataset.favorite)); return; }

  const openMovie = event.target.closest("[data-open-movie]");
  if (openMovie) { location.hash = `/movies/${openMovie.dataset.openMovie}`; return; }

  const detailFavorite = event.target.closest("[data-detail-favorite]");
  if (detailFavorite) { await toggleFavorite(Number(detailFavorite.dataset.detailFavorite)); return; }

  const logout = event.target.closest("[data-action='logout']");
  if (logout) { clearSession(); location.hash = "/"; toast("Вы вышли из аккаунта"); return; }

  const passwordToggle = event.target.closest("[data-password-toggle]");
  if (passwordToggle) { const input=passwordToggle.parentElement.querySelector("input"); input.type=input.type==="password"?"text":"password"; passwordToggle.textContent=input.type==="password"?"Показать":"Скрыть"; return; }

  const genreButton = event.target.closest("[data-genre]");
  if (genreButton) { state.catalog.genre=genreButton.dataset.genre; state.catalog.page=1; document.querySelectorAll("[data-genre]").forEach(b=>b.classList.toggle("active",b===genreButton)); renderCatalog(); return; }

  if (event.target.closest("#reset-catalog")) {
    state.catalog = { search:"", genre:"", year:"", minRating:"", sort:"recent", page:1 };
    route();
    return;
  }

  const pageButton = event.target.closest("[data-page]");
  if (pageButton && !pageButton.disabled) { state.catalog.page=Number(pageButton.dataset.page); renderCatalog(); return; }

  const scoreButton = event.target.closest("[data-score]");
  if (scoreButton) {
    const movieId = Number(location.hash.split("/").pop());
    const existing = state.ratings.find(r=>r.movie_id===movieId);
    const score = Number(scoreButton.dataset.score);
    try {
      if (existing) await api(`/ratings/${existing.id}`, { method:"PUT", body:JSON.stringify({movie_id:movieId,score}) });
      else await api("/ratings",{method:"POST",body:JSON.stringify({movie_id:movieId,score})});
      await loadPrivateLists();
      toast(existing?"Оценка изменена":"Оценка сохранена");
      route();
    } catch (error) { toast(error.message,"error"); }
  }

  const deleteRating = event.target.closest("#delete-rating");
  if (deleteRating) {
    try { await api(`/ratings/${deleteRating.dataset.ratingId}`,{method:"DELETE"}); await loadPrivateLists(); toast("Оценка удалена"); route(); } catch(error){toast(error.message,"error");}
  }
});

window.addEventListener("hashchange", route);

async function initApp() {
  renderHeader();
  if (state.token) {
    await Promise.all([loadSession(), loadPrivateLists()]);
  }
  appInitialized = true;
  await route();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initApp, { once: true });
} else {
  initApp();
}

document.addEventListener("keydown", event => {
  if ((event.key==="Enter"||event.key===" ") && event.target.matches("[data-open-movie]")) { event.preventDefault(); location.hash=`/movies/${event.target.dataset.openMovie}`; }
});

document.addEventListener("input", event => {
  if (event.target.id === "admin-search") {
    const query=event.target.value.toLocaleLowerCase("ru");
    document.querySelectorAll("#admin-content tbody tr[data-search]").forEach(row=>row.hidden=!row.dataset.search.includes(query));
  }
  if (event.target.id === "rating-admin-search") {
    const query = event.target.value.toLocaleLowerCase("ru");
    document.querySelectorAll("[data-rating-row]").forEach(row => {
      row.hidden = !row.dataset.search.includes(query);
    });
  }
  if (event.target.id==="catalog-search") {
    state.catalog.search=event.target.value; state.catalog.page=1;
    clearTimeout(window.catalogTimer); window.catalogTimer=setTimeout(renderCatalog,180);
  }
});

document.addEventListener("change", event => {
  if (["admin-role","admin-status"].includes(event.target.id)) {
    const role=document.querySelector("#admin-role")?.value||"", status=document.querySelector("#admin-status")?.value||"";
    document.querySelectorAll("#admin-content tbody tr[data-admin-user]").forEach(row=>row.hidden=!!((role&&row.dataset.role!==role)||(status&&row.dataset.status!==status)));
  }
  if (event.target.id === "rating-admin-score") {
    const score = event.target.value;
    document.querySelectorAll("[data-rating-row]").forEach(row => {
      row.hidden = Boolean(score && row.dataset.score !== score);
    });
  }
  if (event.target.id === "rating-admin-sort") {
    const tbody = document.querySelector("#admin-content tbody");
    if (!tbody) return;
    const rows = [...tbody.querySelectorAll("[data-rating-row]")];
    rows.sort((a, b) => {
      const diff = new Date(a.dataset.created).getTime() - new Date(b.dataset.created).getTime();
      return event.target.value === "asc" ? diff : -diff;
    }).forEach(row => tbody.append(row));
  }
  if (event.target.id==="year-select") {
    if (event.target.value && !event.target.checkValidity()) {
      toast("Укажите год от 1888 до 2100", "error");
      event.target.value = state.catalog.year;
      return;
    }
    state.catalog.year=event.target.value;
    state.catalog.page=1;
    renderCatalog();
  }
  if (event.target.id==="rating-select") { state.catalog.minRating=event.target.value; state.catalog.page=1; renderCatalog(); }
  if (event.target.id==="catalog-sort") { state.catalog.sort=event.target.value; state.catalog.page=1; renderCatalog(); }
});

document.addEventListener("submit", async event => {
  if (event.target.id==="profile-form") {
    event.preventDefault();
    const form = event.target;
    const submit = form.querySelector("[type='submit']");
    submit.disabled = true;
    const formData = new FormData(form);
    let valid = true;
    form.querySelectorAll("[required]").forEach(input => {
      if (!input.checkValidity()) {
        valid = false;
        const field = input.closest(".field");
        field?.classList.add("invalid");
        const error = field?.querySelector(".field-error");
        if (error) error.textContent = input.validity.typeMismatch ? "Введите корректный email" : "Заполните это поле";
      }
    });
    if (!valid) { submit.disabled = false; return; }
    try {
      state.user = await api("/users/me", {
        method: "PATCH",
        body: JSON.stringify({
          username: String(formData.get("username")).trim(),
          email: String(formData.get("email")).trim(),
        }),
      });
      renderHeader();
      toast("Личные данные сохранены");
      route();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      submit.disabled = false;
    }
  }

  if (event.target.id==="auth-form") {
    event.preventDefault();
    const mode=(location.hash||"#/login").includes("register")?"register":"login";
    const form=event.target;
    const submit=form.querySelector("[type='submit']");
    submit.disabled=true;
    const formData=new FormData(form);
    const body={email:String(formData.get("email")).trim(),password:String(formData.get("password"))};
    if(mode==="register") body.username=String(formData.get("username")).trim();
    form.querySelectorAll(".field").forEach(field=>field.classList.remove("invalid"));
    let valid=true;
    form.querySelectorAll("[required]").forEach(input=>{
      if(!input.checkValidity()){ valid=false; const field=input.closest(".field"); field?.classList.add("invalid"); const error=field?.querySelector(".field-error"); if(error) error.textContent=input.validity.typeMismatch?"Введите корректный email":input.name==="password"?"Пароль должен содержать от 8 до 128 символов":"Заполните это поле"; }
    });
    if(!valid){submit.disabled=false;return;}
    try {
      if(mode==="register"){ await api("/users/register",{method:"POST",body:JSON.stringify(body)}); toast("Аккаунт создан"); }
      const token=await api("/users/login",{method:"POST",body:JSON.stringify({email:body.email,password:body.password})});
      setToken(token.access_token);
      await loadSession();
      await loadPrivateLists();
      location.hash="/favorites";
      toast(mode==="register"?"Добро пожаловать":"С возвращением");
    } catch(error){
      const feedback=form.querySelector('[data-field="password"] .field-error');
      if(feedback) feedback.textContent=error.message;
      toast(error.message,"error");
    } finally { submit.disabled=false; }
  }

  if (event.target.id==="password-form") {
    event.preventDefault();
    const form = event.target;
    const submit=form.querySelector("[type='submit']");
    submit.disabled = true;
    const currentPassword = form.elements.current_password.value;
    const newPassword = form.elements.new_password.value;
    form.querySelectorAll(".field").forEach(field => field.classList.remove("invalid"));
    let valid = true;
    form.querySelectorAll("[required]").forEach(input => {
      if (!input.checkValidity()) {
        valid = false;
        const field = input.closest(".field");
        field?.classList.add("invalid");
        const error = field?.querySelector(".field-error");
        if (error) error.textContent = input.name === "new_password"
          ? "Новый пароль должен содержать от 8 до 128 символов"
          : "Введите текущий пароль";
      }
    });

    if (!valid) { submit.disabled = false; return; }
    try {
      await api("/users/me/password", {
        method:"PUT",
        body: JSON.stringify({current_password:currentPassword,new_password:newPassword})
      });
      form.reset();
      toast("Пароль успешно изменён");
    } catch (error) {
      const errorField = form.querySelector(".field:last-of-type");
      errorField?.classList.add("invalid");
      const errorText = errorField?.querySelector(".field-error");
      if (errorText) errorText.textContent = error.message;
      toast(error.message, "error");
    } finally {
      submit.disabled = false;
    }
  }
});
