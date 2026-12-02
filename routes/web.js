import { Router } from "express";
import multer from "multer";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import missionsController from "../controllers/missionsController.js";
import turtlesController from "../controllers/turtlesController.js";
import dashboardController from "../controllers/dashboardController.js";
import teamController from "../controllers/teamController.js";
import profileController from "../controllers/profileController.js";
import {
  ensureAdmin,
  ensureAdminOrFounder,
  ensureAuth,
} from "../middleware/auth.js";
import { getPlatformSummary, getAboutMetrics } from "../models/summaryModel.js";
import missionsModel from "../models/missionsModel.js";
import componentsModel from "../models/componentsModel.js";
import commissionsModel from "../models/commissionsModel.js";
import ecojoinerProfilesModel from "../models/ecojoinerProfilesModel.js";
import { renderManagementPage } from "../controllers/usersController.js";
import config from "../config/env.js";
import { renderThanks as renderContributionThanks } from "../controllers/contributionsController.js";
import {
  THEME_COOKIE,
  THEME_COOKIE_OPTIONS,
  isSupportedTheme,
} from "../middleware/theme.js";

const router = Router();
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const uploadDir = path.resolve(__dirname, "../public/uploads");

if (!fs.existsSync(uploadDir)) {
  fs.mkdirSync(uploadDir, { recursive: true });
}

const storage = multer.diskStorage({
  destination: uploadDir,
  filename: (req, file, cb) => {
    const unique = `${Date.now()}-${Math.round(Math.random() * 1e9)}`;
    const ext = path.extname(file.originalname) || ".jpg";
    cb(null, `${unique}${ext}`);
  },
});

const profileUpload = multer({ storage });

router.get("/", async (req, res, next) => {
  try {
    const [summary, missions] = await Promise.all([
      getPlatformSummary(),
      missionsModel.getAllWithHub({ status: "active" }),
    ]);
    return res.render("index", {
      pageTitle: "HopeTurtles.org",
      summary,
      missions,
    });
  } catch (error) {
    return next(error);
  }
});

router.get("/report", (req, res) =>
  res.render("report", { pageTitle: "Report a Found Turtle" }),
);

router.get("/about", async (req, res, next) => {
  try {
    const aboutMetrics = await getAboutMetrics();
    return res.render("about", {
      pageTitle: "About the Hope Turtle Project",
      aboutMetrics,
    });
  } catch (error) {
    if (process.env.NODE_ENV !== "production") {
      console.error("Failed to load about page metrics", error);
    }
    try {
      return res.render("about", {
        pageTitle: "About the Hope Turtle Project",
        aboutMetrics: { turtles: 0, users: 0, boats: 0, hubs: 0 },
      });
    } catch (renderError) {
      return next(renderError);
    }
  }
});

router.get("/turtleos", (req, res) => {
  res.render("turtleos", {
    pageTitle: res.locals.t.turtleos_page_title,
  });
});

router.get("/turtles", (req, res) => {
  res.render("turtles", {
    pageTitle: res.locals.t.turtles_page_title || "The Turtles",
  });
});

router.get("/turtles/generate", (req, res) => {
  res.render("generate", {
    pageTitle: res.locals.t.gen_page_title,
    bodyClass: "ocean-bg",
    metaDescription:
      "Generate the engineering files to make an ecojoiner for your choice of bottle.  Build furniture, structures or just set a turtle free.",
    ogImage: "/images/ecojoiner-spec-hero.webp",
  });
});

router.get("/turtles/build", (req, res) => {
  res.render("build", {
    pageTitle: res.locals.t.build_page_title,
    bodyClass: "ocean-bg",
    metaDescription:
      "A step-by-step tutorial for building your own open-source Hope Turtle — anywhere, for under 100 euros.",
    ogImage: "/images/full_turtle-preview-777px.webp",
  });
});

// Form layout only so far — not yet wired to turtle_body's SCAD sources.
// Logged-out visitors get a dedicated login page (same URL, so the login's
// returnTo brings them straight back) since the form runs off their saved
// bottle profiles.
// The page was /turtles/generate_control_bottle until the control unit became
// the control tower (a PVC tube, turtle_body v7.11.0); keep old links working.
router.get("/turtles/generate_control_bottle", (req, res) => {
  res.redirect(301, "/turtles/generate_control_tower");
});

router.get("/turtles/generate_control_tower", async (req, res) => {
  if (!req.session?.user) {
    return res.render("generate_control_tower_login", {
      pageTitle: res.locals.t.cbgen_page_title,
    });
  }
  let profiles = [];
  try {
    profiles = await ecojoinerProfilesModel.getForUser(req.session.user.buwanaId);
  } catch (error) {
    // A saved-profile list failing to load isn't fatal — the form still
    // works for a new bottle.
    console.error("Failed to load bottle profiles for control tower page", error);
  }
  return res.render("generate_control_tower", {
    pageTitle: res.locals.t.cbgen_page_title,
    bodyClass: "ocean-bg",
    profiles,
  });
});

router.get("/ecojoiners", (req, res) => {
  res.render("ecojoiners", {
    pageTitle: res.locals.t.eco_page_title,
  });
});

// Legacy path — the generator moved to /turtles/generate. Preserve the query
// string so ?design=<id> deep links keep working.
router.get("/ecojoiners/generate", (req, res) => {
  const qs = req.originalUrl.includes("?")
    ? req.originalUrl.slice(req.originalUrl.indexOf("?"))
    : "";
  res.redirect(301, `/turtles/generate${qs}`);
});

router.get("/commission", ensureAuth, async (req, res) => {
  let missions = [];
  let components = {};
  let draftCommission = null;
  let draftItems = [];
  try {
    [missions, components, draftCommission] = await Promise.all([
      // Unfiltered, matching the other user-facing mission pickers (e.g. the
      // dashboard's launch-turtle / register-bottle dialogs) — new missions
      // default to 'planned' rather than 'active', so a status filter here
      // left the dropdown empty until missions were explicitly activated.
      missionsModel.getAllWithHub(),
      componentsModel.getCatalog(),
      commissionsModel.getLatestDraftForUser(req.session.user.buwanaId),
    ]);
    if (draftCommission) {
      draftItems = await commissionsModel.getItemsForCommission(draftCommission.commission_id);
    }
  } catch (error) {
    if (process.env.NODE_ENV !== "production") {
      console.error("Failed to load data for commission page", error);
    }
  }
  res.render("commission", {
    pageTitle: "Commission a Turtle",
    bodyClass: "ocean-bg",
    missions,
    turtleBases: components.turtle_base || [],
    foodstuffs: components.foodstuff || [],
    electronicsAddons: components.electronics_addon || [],
    engravings: components.engraving || [],
    draftCommission,
    draftItems,
  });
});

router.get("/openbooks", (req, res) => {
  res.render("openbooks", {
    pageTitle: "Our OpenBooks",
    bodyClass: "ocean-bg",
  });
});

router.get("/contribute", (req, res) => {
  res.render("contribute", {
    pageTitle: res.locals.t.contribute_heading || "Contribute",
    bodyClass: "ocean-bg",
  });
});

// Stripe Checkout's success_url for contributions.
router.get("/contribute/thanks", renderContributionThanks);

router.get("/lookup", (req, res) => {
  res.render("lookup", {
    pageTitle: "Lookup",
    bodyClass: "ocean-bg",
  });
});

router.get("/bottle-lookup", (req, res) => {
  res.redirect(301, "/lookup");
});

router.get("/missions", missionsController.renderExplorer);
router.get("/team", teamController.renderTeamPage);
router.get("/turtles/:id", turtlesController.renderTurtlePage);

router.get("/login", (req, res) => {
  const returnTo = typeof req.query.returnTo === "string" ? req.query.returnTo : "";
  res.redirect(
    returnTo
      ? `/auth/login?returnTo=${encodeURIComponent(returnTo)}`
      : "/auth/login",
  );
});

router.get("/dashboard", ensureAuth, dashboardController.renderDashboard);
router.get("/my-turtle/:id", ensureAuth, dashboardController.renderMyTurtle);
router.get("/admin", ensureAuth, ensureAdmin, dashboardController.renderAdmin);
router.get(
  "/admin/users",
  ensureAuth,
  ensureAdminOrFounder,
  renderManagementPage,
);
router.get("/profile", ensureAuth, profileController.renderProfilePage);
router.post(
  "/profile",
  ensureAuth,
  profileUpload.single("profile_pic"),
  profileController.updateProfile,
);
router.post(
  "/profile/buwana",
  ensureAuth,
  profileController.updateBuwanaProfile,
);
router.post("/profile/privacy", ensureAuth, profileController.updatePrivacy);

// Theme toggle. Saves the cookie the server renders from and, for a logged-in
// user, pushes the choice to Buwana (users_tb.color_mode is the source of
// truth — see Buwana docs/color-mode-policy.md). `sync: false` saves only the
// cookie (used when main.js adopts a mode it found in localStorage).
router.post("/theme", async (req, res) => {
  const { theme, sync } = req.body || {};
  if (!isSupportedTheme(theme)) {
    return res.status(400).json({ success: false, error: "invalid_theme" });
  }
  res.cookie(THEME_COOKIE, theme, THEME_COOKIE_OPTIONS);

  const accessToken = req.session?.tokens?.accessToken;
  let synced = false;
  if (accessToken && sync !== false) {
    try {
      const apiRes = await fetch(
        `${config.auth.buwanaApiUrl}/api/set_color_mode.php`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${accessToken}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ mode: theme }),
        },
      );
      synced = apiRes.ok;
      if (!synced) {
        // Expired token or no buwana:profile.write — the mode still reaches
        // Buwana as ?mode= on the next login.
        console.warn(`⚠️ Buwana color-mode sync failed (HTTP ${apiRes.status})`);
      }
    } catch (err) {
      console.warn("⚠️ Buwana color-mode sync failed:", err.message);
    }
  }
  return res.json({ success: true, theme, synced });
});

router.post("/language", (req, res) => {
  const { lang } = req.body;
  res.cookie("lang", lang, { maxAge: 31536000000, sameSite: "lax" });
  return res.json({ success: true, lang });
});

export default router;
