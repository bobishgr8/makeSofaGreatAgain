// The landing page's way in (PRD EPIC 10a): no separate login button. Donors
// and social workers start a WhatsApp chat with the bot, which recognises
// their number and replies with links into the app (whatsapp-bot/index.js).
// "I'm new here" offers sign-up as a donor or a social worker.
//
// Without a bot number (BOT_WHATSAPP unset, e.g. local dev) the two buttons
// go to the login page instead.

import { useState } from "react";
import { Link } from "react-router-dom";

import { useFormConfig } from "../../app/FormConfigContext";
import { whatsappLink } from "../../common/notifications";

const ROLES = [
  { key: "donor", label: "I'm a donor", greeting: "Hi ReFurbish, I'm a donor" },
  { key: "social_worker", label: "I'm a social worker", greeting: "Hi ReFurbish, I'm a social worker" },
] as const;

export default function WhatsAppEntry() {
  const { botWhatsapp } = useFormConfig();
  const [newHere, setNewHere] = useState(false);

  return (
    <div className="whatsapp-entry">
      <div className="landing-hero-actions">
        {ROLES.map((role, index) =>
          botWhatsapp ? (
            <a
              key={role.key}
              className={`button ${index ? "secondary" : ""}`}
              href={whatsappLink(botWhatsapp, role.greeting)}
              target="_blank"
              rel="noreferrer"
            >
              {role.label}
            </a>
          ) : (
            <Link key={role.key} className={`button ${index ? "secondary" : ""}`} to="/login">
              {role.label}
            </Link>
          ),
        )}
        <button
          type="button"
          className="button secondary"
          aria-expanded={newHere}
          aria-controls="new-here-options"
          onClick={() => setNewHere((open) => !open)}
        >
          I'm new here
        </button>
      </div>

      {newHere && (
        <div id="new-here-options" className="whatsapp-entry-new" role="group" aria-label="Sign up as">
          <p>Welcome! How would you like to use ReFurbish?</p>
          <div className="landing-hero-actions">
            {ROLES.map((role) => (
              <Link key={role.key} className="button secondary" to={`/register?role=${role.key}`}>
                {role.label}
              </Link>
            ))}
          </div>
        </div>
      )}

      {botWhatsapp && (
        <p className="whatsapp-entry-note">
          We&rsquo;ll reply on WhatsApp with links to your donations or cases.
        </p>
      )}
    </div>
  );
}
