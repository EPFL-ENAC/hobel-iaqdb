import { defineStore } from 'pinia';
import { LocalStorage } from 'quasar';

const APP_STORAGE_NAME = 'iaq_settings';

/** the climate classification the filters, charts and map show (#235) */
export type ClimateScheme = 'koppen' | 'ashrae';

export type Settings = {
  intro_shown: boolean;
  climate_scheme?: ClimateScheme;
};

export const useSettingsStore = defineStore('settings', () => {
  const settings = ref<Settings>();

  function initSettings(): Settings {
    if (settings.value != undefined) return settings.value;
    let settingsData: Settings = {
      intro_shown: false,
    };
    const settingsSaved = LocalStorage.getItem(APP_STORAGE_NAME);
    // cookies.get() declares to return a string but apparently it automatically parses the JSON string to an object
    if (settingsSaved !== null) {
      if (typeof settingsSaved === 'string') {
        settingsData = JSON.parse(settingsSaved);
      } else if (typeof settingsSaved === 'object') {
        settingsData = settingsSaved as Settings;
      }
    }
    settings.value = settingsData;
    return settings.value;
  }

  function saveSettings(settingsData: Settings) {
    settings.value = { ...settings.value, ...settingsData };
    LocalStorage.set(APP_STORAGE_NAME, JSON.stringify(settings.value));
  }

  /** Köppen-Geiger unless the reader picked ASHRAE 169, kept between visits */
  const climateScheme = computed<ClimateScheme>({
    get: () => settings.value?.climate_scheme ?? 'koppen',
    set: (value) => saveSettings({ ...initSettings(), climate_scheme: value }),
  });

  return {
    settings,
    initSettings,
    saveSettings,
    climateScheme,
  };
});
