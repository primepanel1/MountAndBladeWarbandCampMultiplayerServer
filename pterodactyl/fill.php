<?php
// php fill.php node|servers : fills the panel; running it again changes only what differs.
chdir('/app'); require '/app/vendor/autoload.php';
$app = require '/app/bootstrap/app.php'; $app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
use Pterodactyl\Models\{Location, Node, Allocation, Nest, Egg, Server, User};
$ip = getenv('WOR_IP'); $wp = (int) getenv('WOR_WP'); $n = getenv('WOR_NET') ?: '10.213'; $kok = getenv('WOR_KOK') . '/wings';
if ($argv[1] === 'node') {
    // Blueprint would report its use to its makers
    Illuminate\Support\Facades\DB::table('settings')->where('key', 'like', 'blueprint::%telemetry_enabled')->update(['value' => 'b:0;']);
    $loc = Location::query()->firstOrCreate(['short' => 'wor'], ['long' => 'War Of Realms']);
    $node = Node::query()->where('name', 'WoR')->first() ?? $app->make(Pterodactyl\Services\Nodes\NodeCreationService::class)->handle([
        'name' => 'WoR', 'description' => 'Game servers', 'location_id' => $loc->id, 'public' => true, 'fqdn' => $ip, 'scheme' => 'http', 'behind_proxy' => false,
        'memory' => 1024, 'memory_overallocate' => -1, 'disk' => 1024, 'disk_overallocate' => -1, 'upload_size' => 100,
        'daemonListen' => $wp, 'daemonSFTP' => 2022, 'daemonBase' => "$kok/volumes"]);
    // what the machine really has; the servers' limits are ceilings, not reservations, so together they may be more
    $node->forceFill(['fqdn' => $ip, 'memory' => (int) getenv('WOR_RAM_MB'), 'memory_overallocate' => -1, 'disk' => (int) getenv('WOR_DISK_MB'), 'disk_overallocate' => -1])->save();
    $app->make(Pterodactyl\Services\Allocations\AssignmentService::class)->handle($node, ['allocation_ip' => '0.0.0.0', 'allocation_alias' => $ip, 'allocation_ports' => [getenv('WOR_PORTS') ?: '7300-7899']]);
    Allocation::query()->where('node_id', $node->id)->update(['ip_alias' => $ip]);
    $c = $node->refresh()->getConfiguration();
    $c['remote'] = rtrim(config('app.url'), '/');
    $c['ignore_panel_config_updates'] = true;
    $c['system'] = ['root_directory' => $kok, 'log_directory' => "$kok/log", 'data' => "$kok/volumes", 'archive_directory' => "$kok/archives",
        'backup_directory' => "$kok/backups", 'tmp_directory' => "$kok/tmp", 'timezone' => getenv('WOR_TZ') ?: 'UTC', 'machine_id' => ['enabled' => false],
        'sftp' => ['bind_port' => 2022]];
    $c['docker'] = ['network' => ['name' => 'pterodactyl_nw', 'network_mode' => 'pterodactyl_nw', 'interface' => "$n.32.1",
        'interfaces' => ['v4' => ['subnet' => "$n.32.0/20", 'gateway' => "$n.32.1"]]]];
    echo Symfony\Component\Yaml\Yaml::dump($c, 6, 2, Symfony\Component\Yaml\Yaml::DUMP_EMPTY_ARRAY_AS_SEQUENCE);
    exit;
}
$owner = User::query()->where('root_admin', true)->orderBy('id')->firstOrFail();
$node = Node::query()->where('name', 'WoR')->firstOrFail();
$nest = Nest::query()->where('name', 'War Of Realms')->first() ?? $app->make(Pterodactyl\Services\Nests\NestCreationService::class)->handle(['name' => 'War Of Realms', 'description' => 'Warband WSE2 servers'], 'wor@example.invalid');
$eggs = [];
foreach (['battle' => ['WoR Battle', 'egg-wor-battle.json'], 'location' => ['WoR Location', 'egg-wor-location.json']] as $kind => [$name, $file]) {
    $up = new Illuminate\Http\UploadedFile("/wor/$file", $file, 'application/json', null, true);
    $egg = Egg::query()->where('nest_id', $nest->id)->where('name', $name)->first();
    $eggs[$kind] = $egg ? $app->make(Pterodactyl\Services\Eggs\Sharing\EggUpdateImporterService::class)->handle($egg, $up)
        : $app->make(Pterodactyl\Services\Eggs\Sharing\EggImporterService::class)->handle($up, $nest->id);
}
// the battle servers and one server for every place of the game, by its real name
$want = [];
for ($i = 1; $i <= (int) (getenv('WOR_BATTLES') ?: 6); $i++) { $want[] = ['battle', "Savaş Meydanı $i", null, 4096, 800, 4096]; }
foreach (array_slice(json_decode(file_get_contents('/wor/places.json'), true), 0, (int) (getenv('WOR_PLACES') ?: 1000)) as $m) { $want[] = ['location', $m['name'], $m['scene'], 1024, 400, 1024]; }
$have = ['battle' => [], 'location' => []];
foreach ($eggs as $kind => $egg) {
    foreach (Server::query()->where('egg_id', $egg->id)->orderBy('id')->get() as $s) {   // not with('variables'): the panel then leaves their values empty
        $map = $s->variables->firstWhere('env_variable', 'WOR_MAP')?->server_value;
        if ($kind === 'location') { $have[$kind][$map] ??= $s; } else { $have[$kind][] = $s; }
    }
}
$made = 0; $n = 0;   // a server that is there stays as you made it
foreach ($want as [$kind, $name, $scene, $mem, $cpu, $disk]) {
    $s = $kind === 'location' ? ($have[$kind][$scene] ?? null) : ($have[$kind][$n++] ?? null);
    $egg = $eggs[$kind];
    if (!$s) {
        $env = $egg->variables()->get()->mapWithKeys(fn ($v) => [$v->env_variable => $v->default_value])->all();
        if ($scene) { $env['WOR_MAP'] = $scene; }
        $env['WOR_PASS'] = bin2hex(random_bytes(8));
        $free = Allocation::query()->where('node_id', $node->id)->whereNull('server_id')->orderBy('port')->firstOrFail();
        $s = $app->make(Pterodactyl\Services\Servers\ServerCreationService::class)->handle(['name' => $name, 'owner_id' => $owner->id, 'node_id' => $node->id,
            'allocation_id' => $free->id, 'nest_id' => $nest->id, 'egg_id' => $egg->id, 'startup' => $egg->startup, 'image' => array_values($egg->docker_images)[0],
            'environment' => $env, 'memory' => $mem, 'swap' => 0, 'disk' => $disk, 'io' => 500, 'cpu' => $cpu, 'skip_scripts' => true, 'oom_disabled' => false,
            'start_on_completion' => false]);
        if (++$made % 50 === 0) { echo "$made servers made\n"; }
    }
}
echo count($want) . " servers, $made of them new\n";
$signal = $argv[2] ?? '';   // start, or restart after the image changed
if (!in_array($signal, ['start', 'restart'], true)) { exit; }
// two a second: each one needs about ten seconds of one core to open its map
$i = 0; $bad = 0; $power = $app->make(Pterodactyl\Repositories\Wings\DaemonPowerRepository::class);
foreach (Server::query()->whereIn('egg_id', [$eggs['battle']->id, $eggs['location']->id])->orderBy('id')->get() as $s) {
    try { $power->setServer($s)->send($signal); } catch (Throwable $e) { $bad++; if ($bad < 4) { echo "$s->name: " . substr($e->getMessage(), 0, 200) . "\n"; } }
    if (++$i % 50 === 0) { echo "$i told to $signal\n"; }
    usleep(500000);
}
echo "$i told to $signal, $bad failed\n";
