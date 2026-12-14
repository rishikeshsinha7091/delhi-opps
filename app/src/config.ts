// Where the pipeline publishes its output (public repo, no auth needed).
export const LISTINGS_URL =
  'https://raw.githubusercontent.com/rishikeshsinha7091/delhi-opps/main/data/listings.json';

export const FETCH_TIMEOUT_MS = 15000;

// Background refresh for "new listing" alerts. Android treats this as a minimum, not a schedule.
export const BACKGROUND_TASK_NAME = 'delhiopps-background-sync';
export const BACKGROUND_INTERVAL_MINUTES = 6 * 60;

export const NOTIFICATION_CHANNEL_ID = 'new-listings';
