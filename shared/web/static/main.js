import { computed, createApp, ref } from 'vue';
import { CdxMessage, CdxProgressIndicator, CdxTable } from '@wikimedia/codex';

const bot = JSON.parse(document.getElementById('app').dataset.bot);
const page = bot.name.replaceAll(' ', '_');
const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const two = n => String(n).padStart(2, '0');

// cron times in words, or as they are when it's something unusual
function words(schedule) {
  if (!schedule) return 'All the time';
  if (schedule === '@hourly') return 'Every hour';
  if (schedule === '@daily') return 'Every day';
  const [minute, hour, day, month, weekday, more] = schedule.trim().split(/\s+/);
  const every = part => /^\*\/\d+$/.test(part || '') && +part.slice(2);
  const list = part => /^\d+(,\d+)*$/.test(part || '') && part.split(',');
  if (more || month !== '*') return schedule;
  if (every(minute) && hour === '*' && day === '*' && weekday === '*') return `Every ${every(minute)} minutes`;
  if (!list(minute)) return schedule;
  const past = list(minute).map(m => ':' + two(m)).join(', ');
  if (day === '*' && weekday === '*') {
    if (hour === '*') return `Every hour at ${past}`;
    if (every(hour)) return `Every ${every(hour)} hours at ${past}`;
  }
  if (!list(hour) || list(minute).length > 1) return schedule;
  const at = list(hour).map(h => two(h) + past).join(', ');
  if (day === '*' && weekday === '*') return `Every day at ${at}`;
  if (every(day) && weekday === '*') return `Every ${every(day)} days at ${at}`;
  if (day === '*' && /^[0-7]$/.test(weekday)) return `${days[weekday % 7]}s at ${at}`;
  return schedule;
}

const time = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' });
const show = at => (at ? time.format(new Date(at)) : '');

const small = matchMedia('(max-width: 640px)');
const phone = ref(small.matches);
small.addEventListener('change', () => { phone.value = small.matches; });

const JobTable = {
  props: { jobs: Array, caption: String },
  components: { CdxTable },
  setup() {
    // on phones the schedule goes under the name
    const columns = computed(() => [
      { id: 'name', label: 'Job' }, ...(phone.value ? [] : [{ id: 'schedule', label: 'Runs' }]), { id: 'last', label: 'Last run' },
      ...(phone.value ? [] : [{ id: 'next', label: 'Next run' }]), { id: 'status', label: 'Status' }
    ]);
    // toolforge says pending for a job that waits for its next run
    // so show how the last run went
    const results = { done: 'Done', failed: 'Failed', off: 'Switched off', stopped: 'Stopped' };
    const status = row => (row.schedule && row.status === 'pending' ? results[row.result] || 'Waiting' : row.status.charAt(0).toUpperCase() + row.status.slice(1));
    const links = row => [
      { text: 'Page', url: row.page }, { text: 'Switch', url: row.switch }, { text: 'Logs', url: row.logs ? '/logs/' + row.name : '' }
    ].filter(link => link.url);
    return { columns, links, phone, show, status, words };
  },
  template: `
<cdx-table :caption="caption" hide-caption :columns="columns" :data="jobs">
  <template #item-name="{ row }">
    <a v-if="row.code" class="job" :href="row.code">{{ row.name }}</a><span v-else class="job">{{ row.name }}</span>
    <div v-if="row.about" class="small">{{ row.about }} <template v-for="(link, i) in links(row)" :key="link.text">{{ i ? ', ' : '' }}<a :href="link.url">{{ link.text }}</a></template></div>
    <div v-if="row.trial" class="small">Trial: {{ row.trial }}<template v-if="row.brfa">. <a :href="row.brfa">BRFA</a></template><template v-if="row.diffs">, <a :href="'/trial/' + row.name">Edits</a></template></div>
    <div v-if="phone" class="small">{{ words(row.schedule) }}</div>
  </template>
  <template #item-schedule="{ item }"><span :title="item">{{ words(item) }}</span></template>
  <template #item-last="{ item }"><span :class="{ nw: !phone }">{{ show(item) }}</span></template>
  <template #item-next="{ item }"><span class="nw">{{ show(item) }}</span></template>
  <template #item-status="{ row }"><span class="nw" :class="{ bad: status(row) === 'Failed' }">{{ status(row) }}</span><div v-if="row.info" class="small nw">{{ row.info }}</div></template>
</cdx-table>`
};

// 503 means it's already loading for someone else, so ask again
async function load(url) {
  for (let i = 0; i < 20; i++) {
    const r = await fetch(url);
    if (r.ok) return r.json();
    if (r.status !== 503) break;
    await new Promise(done => { setTimeout(done, 1500); });
  }
  throw new Error(url);
}

const App = {
  components: { CdxMessage, CdxProgressIndicator, JobTable },
  setup() {
    const data = ref(null), error = ref('');
    load('/api/jobs').then(found => { data.value = found; })
      .catch(() => { error.value = 'The jobs could not be loaded. Please reload the page.'; });
    const own = computed(() => data.value.jobs.filter(job => job.own));
    const other = computed(() => data.value.jobs.filter(job => !job.own));
    return { bot, data, error, other, own, page, show };
  },
  template: `
<header>
  <h1><img :src="bot.logo" alt="" width="36" height="36">{{ bot.name }}</h1>
  <p>Wikimedia bot by Max. It runs on Toolforge as {{ bot.tool }}.</p>
</header>
<main>
  <div class="links">
    <section v-for="wiki in bot.wikis" :key="wiki.url">
      <h2>{{ wiki.name }}</h2>
      <ul>
        <li><a :href="wiki.url + 'User:' + page">User page</a></li>
        <li><a :href="wiki.url + 'User_talk:' + page">Talk page</a></li>
        <li><a :href="wiki.url + 'Special:Contributions/' + page">Contributions</a></li>
      </ul>
    </section>
    <section>
      <h2>Account and tool</h2>
      <ul>
        <li><a :href="'https://meta.wikimedia.org/wiki/Special:CentralAuth/' + page">CentralAuth</a></li>
        <li><a :href="'https://toolsadmin.wikimedia.org/tools/id/' + bot.tool">Toolsadmin</a></li>
        <li><a :href="'https://k8s-status.toolforge.org/namespaces/tool-' + bot.tool + '/'">K8s status</a></li>
        <li v-if="bot.switch"><a :href="bot.switch">Switch for all tasks</a></li>
      </ul>
    </section>
    <section v-if="bot.moved.length">
      <h2>Moved to maxtools</h2>
      <ul><li v-for="one in bot.moved" :key="one.url"><a :href="one.url">{{ one.name }}</a></li></ul>
    </section>
  </div>
  <cdx-message v-if="error" type="error">{{ error }}</cdx-message>
  <div v-else-if="!data" class="loading"><cdx-progress-indicator>Loading jobs</cdx-progress-indicator></div>
  <template v-else>
    <h2>Tasks</h2>
    <cdx-message v-if="!data.live" type="warning">Toolforge did not answer, so the last run, next run and status are missing.</cdx-message>
    <job-table :jobs="own" caption="Tasks"/>
    <h2>Other jobs</h2>
    <job-table :jobs="other" caption="Other jobs"/>
    <p v-if="data.live" class="small">Times are in UTC. Checked at {{ show(data.checked * 1000) }}.</p>
  </template>
</main>
<footer>
  <p>Brought to you by <a href="https://meta.wikimedia.org/wiki/User:Max">Max</a></p>
  <p><a :href="bot.source">Source</a> &middot; <a :href="bot.source + '/issues'">Report an issue</a></p>
</footer>`
};

createApp(App).mount('#app');
