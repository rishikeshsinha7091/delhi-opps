// Optional "new listing" alerts: a background task refreshes the cache every few
// hours (Android decides exactly when) and posts a local notification if new
// AI-checked listings appeared. No push server is involved.
import * as BackgroundTask from 'expo-background-task';
import * as Notifications from 'expo-notifications';
import * as TaskManager from 'expo-task-manager';
import { Platform } from 'react-native';

import { BACKGROUND_INTERVAL_MINUTES, BACKGROUND_TASK_NAME, NOTIFICATION_CHANNEL_ID } from './config';
import { getMeta, setMeta } from './db';
import { alertText } from './logic';
import { syncListings } from './sync';

// Must run at import time (module scope), so index.ts imports this file first.
TaskManager.defineTask(BACKGROUND_TASK_NAME, async () => {
  try {
    const result = await syncListings();
    if (!result.ok) return BackgroundTask.BackgroundTaskResult.Failed;
    if ((await getMeta('alerts_enabled')) === '1') {
      await notify(result.added);
    }
    return BackgroundTask.BackgroundTaskResult.Success;
  } catch {
    return BackgroundTask.BackgroundTaskResult.Failed;
  }
});

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

async function ensureChannel(): Promise<void> {
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync(NOTIFICATION_CHANNEL_ID, {
      name: 'New opportunities',
      importance: Notifications.AndroidImportance.DEFAULT,
    });
  }
}

export async function notify(added: Parameters<typeof alertText>[0]): Promise<void> {
  const text = alertText(added);
  if (!text) return;
  await ensureChannel();
  await Notifications.scheduleNotificationAsync({
    content: { title: text.title, body: text.body },
    trigger: Platform.OS === 'android' ? { channelId: NOTIFICATION_CHANNEL_ID } : null,
  });
}

/** Turn alerts on: ask for notification permission, then schedule the background refresh. */
export async function enableAlerts(): Promise<{ ok: boolean; reason?: string }> {
  await ensureChannel();
  let perm = await Notifications.getPermissionsAsync();
  if (!perm.granted) perm = await Notifications.requestPermissionsAsync();
  if (!perm.granted) return { ok: false, reason: 'Notification permission was not granted.' };

  const status = await BackgroundTask.getStatusAsync();
  if (status === BackgroundTask.BackgroundTaskStatus.Restricted) {
    return { ok: false, reason: 'Background refresh is restricted on this device (battery saver?).' };
  }
  if (!(await TaskManager.isTaskRegisteredAsync(BACKGROUND_TASK_NAME))) {
    await BackgroundTask.registerTaskAsync(BACKGROUND_TASK_NAME, {
      minimumInterval: BACKGROUND_INTERVAL_MINUTES,
    });
  }
  await setMeta('alerts_enabled', '1');
  return { ok: true };
}

export async function disableAlerts(): Promise<void> {
  await setMeta('alerts_enabled', '0');
  if (await TaskManager.isTaskRegisteredAsync(BACKGROUND_TASK_NAME)) {
    await BackgroundTask.unregisterTaskAsync(BACKGROUND_TASK_NAME);
  }
}
