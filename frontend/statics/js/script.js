document.addEventListener("DOMContentLoaded", () => {
    const labGrid = document.getElementById("lab-grid");
    const labFeedback = document.getElementById("lab-feedback");
    const labCountLabel = document.getElementById("lab-count-label");
    const publishedLabsCount = document.getElementById("available-labs-count");
    const searchInput = document.getElementById("lab-search");
    const authDialog = document.getElementById("auth-dialog");
    const authTitle = document.getElementById("auth-title");
    const authFeedback = document.getElementById("auth-feedback");
    const authForms = document.getElementById("auth-forms");
    const accountPanel = document.getElementById("account-panel");
    const loginForm = document.getElementById("login-form");
    const registerForm = document.getElementById("register-form");
    const loginTab = document.getElementById("show-login");
    const registerTab = document.getElementById("show-register");
    const notificationButton = document.getElementById("notification-button");
    const notificationPanel = document.getElementById("notification-panel");
    const sidebar = document.getElementById("sidebar");
    const sidebarScrim = document.getElementById("sidebar-scrim");
    const menuToggle = document.getElementById("menu-toggle");
    const csrfHeaderName = "X-CSRF-Token";
    let labs = [];
    let labsLoaded = false;
    let currentUser = null;
    let csrfToken = "";

    function getErrorMessage(error, fallback) {
        if (error instanceof TypeError) {
            return "Unable to connect to the RedOps service. Check your connection and try again.";
        }
        return error.message || fallback;
    }

    async function readJsonResponse(response, fallback) {
        let result;
        try {
            result = await response.json();
        } catch {
            throw new Error("The server returned an invalid response.");
        }

        if (!response.ok) {
            const error = new Error(
                typeof result.detail === "string" ? result.detail : fallback
            );
            error.status = response.status;
            throw error;
        }
        return result;
    }

    async function requestJson(url, options, fallback) {
        const response = await fetch(url, options);
        return readJsonResponse(response, fallback);
    }

    function setFeedback(message, tone) {
        labFeedback.textContent = message;
        labFeedback.hidden = !message;
        labFeedback.classList.toggle("is-success", Boolean(message) && tone === "success");
        labFeedback.classList.toggle("is-info", Boolean(message) && tone === "info");
    }

    function setAuthFeedback(message, tone) {
        authFeedback.textContent = message;
        authFeedback.hidden = !message;
        authFeedback.classList.toggle("is-success", Boolean(message) && tone === "success");
    }

    function updateAccountDisplay() {
        const username = currentUser ? currentUser.username : "Signed out";
        const role = currentUser ? currentUser.role : "Sign in to access your labs";
        const avatar = currentUser ? currentUser.username.charAt(0).toUpperCase() : "?";

        document.getElementById("sidebar-username").textContent = username;
        document.getElementById("sidebar-role").textContent = role;
        document.getElementById("sidebar-avatar").textContent = avatar;
        document.getElementById("topbar-username").textContent = currentUser ? username : "Sign in";
        document.getElementById("topbar-role").textContent = currentUser ? role : "Account";
        document.getElementById("topbar-avatar").textContent = avatar;
        document.getElementById("account-username").textContent = username;
        document.getElementById("account-role").textContent = role;
        document.getElementById("profile-button").setAttribute(
            "aria-label",
            currentUser ? `Account for ${username}` : "Sign in"
        );
    }

    function setAuthMode(mode) {
        const isRegister = mode === "register";
        loginForm.hidden = isRegister;
        registerForm.hidden = !isRegister;
        loginTab.classList.toggle("is-selected", !isRegister);
        registerTab.classList.toggle("is-selected", isRegister);
        loginTab.setAttribute("aria-pressed", String(!isRegister));
        registerTab.setAttribute("aria-pressed", String(isRegister));
        authTitle.textContent = isRegister ? "Create student account" : "Sign in";
        authFeedback.hidden = true;
        authFeedback.textContent = "";
    }

    function openAuthDialog(mode) {
        const signedIn = Boolean(currentUser);
        authForms.hidden = signedIn;
        accountPanel.hidden = !signedIn;
        authTitle.textContent = signedIn ? "Account" : "Sign in";
        if (!signedIn) {
            setAuthMode(mode || "login");
        }
        if (!authDialog.open) {
            authDialog.showModal();
        }
    }

    function createBadge(label, className) {
        const badge = document.createElement("span");
        badge.className = className;
        badge.textContent = label;
        return badge;
    }

    function showEmptyState(title, message) {
        const emptyState = document.createElement("div");
        emptyState.className = "empty-state";

        const heading = document.createElement("strong");
        heading.textContent = title;
        const description = document.createElement("span");
        description.textContent = message;
        emptyState.append(heading, description);
        labGrid.append(emptyState);
    }

    function renderLabs() {
        if (!labsLoaded) {
            return;
        }

        const query = searchInput.value.trim().toLowerCase();
        const filteredLabs = labs.filter((lab) => {
            const searchableText = [
                lab.title,
                lab.description,
                lab.category,
                lab.difficulty
            ].join(" ").toLowerCase();
            return searchableText.includes(query);
        });

        labGrid.replaceChildren();
        labGrid.setAttribute("aria-busy", "false");

        if (filteredLabs.length === 0) {
            if (labs.length === 0) {
                showEmptyState("No labs are available yet", "Published labs will appear here when they are added.");
            } else {
                showEmptyState("No matching labs", "Try another search term.");
            }
            return;
        }

        filteredLabs.forEach((lab) => {
            const card = document.createElement("article");
            card.className = "lab-card";

            const topline = document.createElement("div");
            topline.className = "lab-card-topline";
            const category = document.createElement("span");
            category.className = "lab-category";
            category.textContent = lab.category || "Uncategorized";

            const status = String(lab.status || "unknown").toLowerCase();
            const statusClass = status === "published" || status === "draft"
                ? `status-${status}`
                : "status-unknown";
            topline.append(category, createBadge(status, `status-badge ${statusClass}`));

            const title = document.createElement("h3");
            title.textContent = lab.title || "Untitled lab";
            const description = document.createElement("p");
            description.className = "lab-description";
            description.textContent = lab.description || "No description is available.";

            const bottom = document.createElement("div");
            bottom.className = "lab-card-bottom";
            bottom.append(createBadge(lab.difficulty || "unspecified", "difficulty-badge"));

            if (status === "published" && Number.isInteger(Number(lab.id)) && Number(lab.id) > 0) {
                const startButton = document.createElement("button");
                startButton.className = "button button-primary start-button";
                startButton.type = "button";
                startButton.textContent = "Create session";
                startButton.addEventListener("click", () => startLab(lab, startButton));
                bottom.append(startButton);
            } else {
                const draftNote = document.createElement("span");
                draftNote.className = "draft-note";
                draftNote.textContent = status === "draft" ? "Not available to start" : "Unavailable";
                bottom.append(draftNote);
            }

            card.append(topline, title, description, bottom);
            labGrid.append(card);
        });
    }

    async function refreshCsrfToken() {
        const result = await requestJson(
            "/api/auth/csrf",
            { headers: { Accept: "application/json" } },
            "Unable to initialize account security."
        );
        if (typeof result.csrf_token !== "string" || !result.csrf_token) {
            throw new Error("The server did not provide a CSRF token.");
        }
        csrfToken = result.csrf_token;
    }

    async function initializeAuthentication() {
        updateAccountDisplay();
        try {
            await refreshCsrfToken();
            const response = await fetch("/api/auth/me", {
                headers: { Accept: "application/json" }
            });
            if (response.status === 401) {
                currentUser = null;
                updateAccountDisplay();
                openAuthDialog("login");
                return;
            }
            currentUser = await readJsonResponse(response, "Unable to verify your account.");
            updateAccountDisplay();
            await loadLabs();
        } catch (error) {
            currentUser = null;
            updateAccountDisplay();
            openAuthDialog("login");
            setAuthFeedback(getErrorMessage(error, "Unable to verify your account."), "error");
        }
    }

    async function submitAuthForm(event, form, endpoint, fallback) {
        event.preventDefault();
        setAuthFeedback("", "");

        try {
            if (!csrfToken) {
                await refreshCsrfToken();
            }
            const payload = Object.fromEntries(new FormData(form).entries());
            const result = await requestJson(
                endpoint,
                {
                    method: "POST",
                    headers: {
                        Accept: "application/json",
                        "Content-Type": "application/json",
                        [csrfHeaderName]: csrfToken
                    },
                    body: JSON.stringify(payload)
                },
                fallback
            );
            if (!result.user || typeof result.csrf_token !== "string") {
                throw new Error("The authentication response is incomplete.");
            }

            csrfToken = result.csrf_token;
            currentUser = result.user;
            updateAccountDisplay();
            authDialog.close();
            setFeedback(`Signed in as ${currentUser.username}.`, "success");
            await loadLabs();
        } catch (error) {
            setAuthFeedback(getErrorMessage(error, fallback), "error");
        }
    }

    async function startLab(lab, button) {
        if (!currentUser) {
            openAuthDialog("login");
            return;
        }

        const originalLabel = button.textContent;
        button.disabled = true;
        button.textContent = "Creating session...";
        setFeedback("", "");

        try {
            const result = await requestJson(
                `/api/labs/${encodeURIComponent(lab.id)}/start`,
                {
                    method: "POST",
                    headers: {
                        Accept: "application/json",
                        [csrfHeaderName]: csrfToken
                    }
                },
                "The lab session could not be created."
            );

            if (!result || !Number.isInteger(Number(result.id))) {
                throw new Error("The lab API returned an invalid session response.");
            }

            button.textContent = `Session created · #${result.id}`;
            button.disabled = false;
            setFeedback(`Session #${result.id} is recorded. An interactive lab runtime is not connected yet.`, "success");
        } catch (error) {
            button.disabled = false;
            button.textContent = originalLabel;
            setFeedback(getErrorMessage(error, "Unable to create the lab session."), "error");
            if (error.status === 401) {
                currentUser = null;
                updateAccountDisplay();
                openAuthDialog("login");
            }
        }
    }

    async function loadLabs() {
        if (!currentUser) {
            labs = [];
            labsLoaded = true;
            publishedLabsCount.textContent = "—";
            labCountLabel.textContent = "Sign in required";
            labGrid.replaceChildren();
            labGrid.setAttribute("aria-busy", "false");
            showEmptyState("Sign in to view labs", "Your published lab catalogue appears after you authenticate.");
            return;
        }

        setFeedback("", "");
        labGrid.setAttribute("aria-busy", "true");
        labCountLabel.textContent = "Loading labs";

        try {
            const result = await requestJson(
                "/api/labs/",
                { headers: { Accept: "application/json" } },
                "The lab catalogue could not be loaded."
            );
            if (!Array.isArray(result)) {
                throw new Error("The lab API returned an unexpected response.");
            }

            labs = result;
            labsLoaded = true;
            const publishedCount = labs.filter((lab) => String(lab.status).toLowerCase() === "published").length;
            publishedLabsCount.textContent = String(publishedCount);
            labCountLabel.textContent = `${labs.length} ${labs.length === 1 ? "lab" : "labs"}`;
            renderLabs();
        } catch (error) {
            labs = [];
            labsLoaded = true;
            publishedLabsCount.textContent = "—";
            labCountLabel.textContent = "Unavailable";
            labGrid.replaceChildren();
            labGrid.setAttribute("aria-busy", "false");
            showEmptyState("Unable to load labs", "Check your connection and try again.");
            setFeedback(getErrorMessage(error, "Unable to load labs. Please try again."), "error");
            if (error.status === 401) {
                currentUser = null;
                updateAccountDisplay();
                openAuthDialog("login");
            }
        }
    }

    async function signOut() {
        setAuthFeedback("", "");
        try {
            const response = await fetch("/api/auth/logout", {
                method: "POST",
                headers: {
                    Accept: "application/json",
                    [csrfHeaderName]: csrfToken
                }
            });
            if (!response.ok) {
                await readJsonResponse(response, "Unable to sign out.");
            }
            currentUser = null;
            csrfToken = "";
            updateAccountDisplay();
            authDialog.close();
            window.location.reload();
        } catch (error) {
            setAuthFeedback(getErrorMessage(error, "Unable to sign out."), "error");
        }
    }

    function setSidebarOpen(isOpen) {
        sidebar.classList.toggle("is-open", isOpen);
        sidebarScrim.hidden = !isOpen;
        menuToggle.setAttribute("aria-expanded", String(isOpen));
        menuToggle.setAttribute("aria-label", isOpen ? "Close navigation menu" : "Open navigation menu");
    }

    searchInput.addEventListener("input", renderLabs);

    document.querySelectorAll("[data-section-link]").forEach((link) => {
        link.addEventListener("click", () => {
            document.querySelectorAll("[data-section-link]").forEach((item) => {
                item.classList.remove("is-active");
                item.removeAttribute("aria-current");
            });
            link.classList.add("is-active");
            link.setAttribute("aria-current", "page");
            setSidebarOpen(false);
        });
    });

    document.querySelectorAll("[data-coming-soon]").forEach((button) => {
        button.addEventListener("click", () => {
            setFeedback(`${button.dataset.comingSoon} is coming soon and is not available yet.`, "info");
            document.getElementById("labs").scrollIntoView({ behavior: "smooth" });
            setSidebarOpen(false);
        });
    });

    document.getElementById("settings-nav").addEventListener("click", () => openAuthDialog("login"));
    document.getElementById("profile-button").addEventListener("click", () => openAuthDialog("login"));
    document.getElementById("auth-close").addEventListener("click", () => authDialog.close());
    document.getElementById("logout-button").addEventListener("click", signOut);
    loginTab.addEventListener("click", () => setAuthMode("login"));
    registerTab.addEventListener("click", () => setAuthMode("register"));
    loginForm.addEventListener("submit", (event) => {
        submitAuthForm(event, loginForm, "/api/auth/login", "Unable to sign in.");
    });
    registerForm.addEventListener("submit", (event) => {
        submitAuthForm(event, registerForm, "/api/auth/register", "Unable to create the account.");
    });

    notificationButton.addEventListener("click", () => {
        const isExpanded = notificationButton.getAttribute("aria-expanded") === "true";
        notificationButton.setAttribute("aria-expanded", String(!isExpanded));
        notificationPanel.hidden = isExpanded;
    });

    menuToggle.addEventListener("click", () => {
        setSidebarOpen(menuToggle.getAttribute("aria-expanded") !== "true");
    });
    sidebarScrim.addEventListener("click", () => setSidebarOpen(false));
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            setSidebarOpen(false);
            notificationPanel.hidden = true;
            notificationButton.setAttribute("aria-expanded", "false");
        }
        if (event.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
            event.preventDefault();
            searchInput.focus();
        }
    });

    initializeAuthentication();
});
