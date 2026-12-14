// Turn off R8 code shrinking for release builds.
// With it on, R8 strips WorkManager's generated database class (used by
// expo-background-task) and the app crashes on launch. A personal app gains
// little from shrinking, so turn it off rather than chase keep-rules.
const { withGradleProperties } = require('expo/config-plugins');

const OFF = {
  'android.enableMinifyInReleaseBuilds': 'false',
  'android.enableShrinkResourcesInReleaseBuilds': 'false',
};

module.exports = function withNoMinify(config) {
  return withGradleProperties(config, (cfg) => {
    for (const [key, value] of Object.entries(OFF)) {
      cfg.modResults = cfg.modResults.filter((p) => !(p.type === 'property' && p.key === key));
      cfg.modResults.push({ type: 'property', key, value });
    }
    return cfg;
  });
};
