import { initializeApp } from 'https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js';
import {
  getAuth,
  GoogleAuthProvider,
  signInWithPopup,
  signOut,
  onAuthStateChanged
} from 'https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js';
import {
  getFirestore,
  doc,
  getDoc,
  setDoc,
  collection,
  addDoc,
  getDocs,
  deleteDoc,
  query,
  orderBy,
  limit,
  serverTimestamp
} from 'https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js';

let app = null;
let auth = null;
let db = null;
let initPromise = null;

function handleFirestoreError(error, operationType, path) {
  const u = auth?.currentUser;
  const errInfo = {
    error: error instanceof Error ? error.message : String(error),
    operationType,
    path,
    authInfo: {
      userId: u?.uid ?? null,
      email: u?.email ?? null,
      emailVerified: u?.emailVerified ?? null,
      isAnonymous: u?.isAnonymous ?? null,
      tenantId: u?.tenantId ?? null,
      providerInfo: (u?.providerData || []).map((p) => ({
        providerId: p.providerId,
        email: p.email
      }))
    }
  };
  console.error('Firestore Error:', JSON.stringify(errInfo));
  throw new Error(JSON.stringify(errInfo));
}

async function ensureInit() {
  if (initPromise) return initPromise;
  initPromise = (async () => {
    const res = await fetch('./firebase-applet-config.json', { cache: 'no-cache' });
    if (!res.ok) throw new Error('Missing firebase-applet-config.json');
    const config = await res.json();
    app = initializeApp(config);
    auth = getAuth(app);
    db = config.firestoreDatabaseId
      ? getFirestore(app, config.firestoreDatabaseId)
      : getFirestore(app);
    return { app, auth, db };
  })();
  return initPromise;
}

window.SteadyReadCloud = {
  ready: false,
  user: null,

  async init(onUserChange) {
    try {
      await ensureInit();
      this.ready = true;
      onAuthStateChanged(auth, async (user) => {
        this.user = user;
        onUserChange?.(user);
      });
    } catch (err) {
      console.warn('Cloud sync unavailable (local mode active):', err?.message || err);
      this.ready = false;
      onUserChange?.(null);
    }
  },

  async signIn() {
    await ensureInit();
    const standaloneUrl = new URL(window.location.href);
    if (standaloneUrl.hostname === '127.0.0.1') {
      standaloneUrl.hostname = 'localhost';
      window.location.replace(standaloneUrl.toString());
      return null;
    }
    const provider = new GoogleAuthProvider();
    const cred = await signInWithPopup(auth, provider);
    return cred.user;
  },

  async signOut() {
    await ensureInit();
    await signOut(auth);
  },

  async loadUserData(uid) {
    if (!uid) return null;
    await ensureInit();
    const profilePath = `users/${uid}`;
    let profile = null;
    try {
      const snap = await getDoc(doc(db, 'users', uid));
      if (snap.exists()) profile = snap.data();
    } catch (err) {
      handleFirestoreError(err, 'get', profilePath);
    }

    const logsPath = `users/${uid}/logs`;
    let logs = [];
    try {
      const q = query(collection(db, 'users', uid, 'logs'), orderBy('createdAt', 'desc'), limit(100));
      const snap = await getDocs(q);
      logs = snap.docs.map((d) => {
        const data = d.data();
        return {
          id: d.id,
          date: data.dateLabel || '',
          storyId: data.storyId || '',
          storyTitle: data.storyTitle || '',
          cardsRead: data.cardsRead || 1,
          outcome: data.outcome || '',
          comfort: data.comfort || 'good',
          presetLabel: data.presetLabel || ''
        };
      });
    } catch (err) {
      handleFirestoreError(err, 'list', logsPath);
    }

    return { profile, logs };
  },

  async saveProfile(uid, payload) {
    if (!uid) return;
    await ensureInit();
    const path = `users/${uid}`;
    try {
      const docData = {
        uid,
        displayName: String(payload.displayName || '').slice(0, 100),
        prefs: payload.prefs,
        bookmark: payload.bookmark || null,
        badges: payload.badges,
        therapistNotes: String(payload.therapistNotes || '').slice(0, 4000),
        updatedAt: serverTimestamp()
      };
      await setDoc(doc(db, 'users', uid), docData, { merge: false });
    } catch (err) {
      handleFirestoreError(err, 'write', path);
    }
  },

  async addLog(uid, entry) {
    if (!uid) return null;
    await ensureInit();
    const path = `users/${uid}/logs`;
    try {
      const ref = await addDoc(collection(db, 'users', uid, 'logs'), {
        ownerId: uid,
        storyId: String(entry.storyId || 'story').slice(0, 80),
        storyTitle: String(entry.storyTitle || 'Story').slice(0, 120),
        cardsRead: Math.max(1, Math.min(500, Number(entry.cardsRead) || 1)),
        outcome: String(entry.outcome || 'Finished episode').slice(0, 60),
        comfort: ['good', 'tired', 'strain'].includes(entry.comfort) ? entry.comfort : 'good',
        presetLabel: String(entry.presetLabel || '').slice(0, 160),
        dateLabel: String(entry.date || '').slice(0, 80),
        createdAt: serverTimestamp()
      });
      return ref.id;
    } catch (err) {
      handleFirestoreError(err, 'create', path);
    }
  },

  async clearLogs(uid, logIds) {
    if (!uid || !Array.isArray(logIds)) return;
    await ensureInit();
    for (const id of logIds) {
      const path = `users/${uid}/logs/${id}`;
      try {
        await deleteDoc(doc(db, 'users', uid, 'logs', id));
      } catch (err) {
        handleFirestoreError(err, 'delete', path);
      }
    }
  }
};
