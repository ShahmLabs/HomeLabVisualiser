"""Summary: Install the RP policy editor in the pinned AWAC release and align WUD.
Description: Check the installed AWAC policy editor and deploy the reviewed revision.
Name: Review-AwacPolicy.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Parameters: --approve supplies the reviewed digest, --rollback restores and --guard checks the guard. Flags are off by default.
Dependencies: Python on Windows and local AWAC deployment
Permissions: Operator with read access and elevated rights for approved changes
Inputs: Pinned desktop release and policy editor
Outputs: Review evidence or deployment result
Logging: Console output and errors
ExitCodes: 0 on success, nonzero on unhandled failure
SideEffects: Approved execution changes AWAC deployment files
Recovery: Restore the previous reviewed deployment and verify service health
Example: python Review-AwacPolicy.py
"""
import argparse
import hashlib
import sys
from pathlib import Path
from types import ModuleType

helper = Path(__file__).with_name("Review-AwacRelay.py")
raw = helper.read_bytes()
if hashlib.sha256(raw).hexdigest() != "5257c666e764711dc7067fc2a22fa916d55fc5514ba29e60525c9ba0836b2758":
    raise RuntimeError("Unexpected relay maintenance helper")
ops = ModuleType("relay_maintenance")
ops.__file__ = str(helper)
exec(compile(raw, str(helper), "exec"), ops.__dict__)
check, digest = ops.check, ops.digest

POLICY = """RP_POLICY = dict(context=262144, output=4096, reserve=10, critical=2048)


def validate_rp_policy(values, total_mib):
    if (type(values) is not dict or values.keys() != RP_POLICY.keys()
            or any(type(v) is not int for v in values.values())
            or values['context'] not in (65536, 131072, 196608, 262144)
            or not 1 <= values['output'] <= 16384
            or not 10 <= values['reserve'] <= 40
            or not 2048 <= values['critical'] <= 8192
            or values['critical'] >= (total_mib * values['reserve'] + 99) // 100):
        raise ValueError('Invalid RP memory or token limits')


def load_rp_policy(path, total_mib):
    try:
        values = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return
    validate_rp_policy(values, total_mib)
    RP_POLICY.update(values)
"""

EDIT = """    def rp_policy(self, request):
        from initial_activation import atomic_json
        from native_chat import validate_rp_policy
        requests = self.requests
        if requests is None:
            raise RuntimeError('Controller not ready')
        with requests.lock:
            total = self.rp_pressure.total_mib
            idle = (not requests.closed and not requests.pressure_held and not requests.desired
                    and requests.target == 'normal' and requests.state == 'unloaded'
                    and (requests.future is None or requests.future.done())
                    and self._allowed() and self.journal.active()['profile'] == 'normal')
            if request['action'] == 'rp-policy-read':
                if set(request) != {'action'}:
                    raise ValueError('Invalid read')
                return dict(values=RP_POLICY.copy(), total=total, editable=idle)
            if not idle or set(request) != {'action', 'before', 'after'}:
                raise RuntimeError('Unload the model before editing RP limits')
            validate_rp_policy(request['before'], total)
            validate_rp_policy(request['after'], total)
            if request['before'] != RP_POLICY:
                raise RuntimeError('RP policy changed')
            atomic_json(self.journal.path.with_name('rp-policy.json'), request['after'])
            RP_POLICY.update(request['after'])
            self.rp_pressure = RpMemoryPressure(total)
            self.configure_rp()
            return dict(values=RP_POLICY.copy())

"""

def patch(name, text):
    if name == "production_host_memory":
        return text.replace("if native is not None and action in RESIDENCY_ACTIONS:",
            "if native is not None and (action in RESIDENCY_ACTIONS or action in ('rp-policy-read','rp-policy-set')):"
        ).replace("                    if set(r)!={'action'}:raise ValueError('Invalid native residency request')\n", ""
        ).replace("                    return native.command(action, sid)",
            """                    if action in ('rp-policy-read','rp-policy-set'):
                        return native.rp_policy(r)
                    if set(r)!={'action'}:raise ValueError('Invalid native residency request')
                    return native.command(action, sid)""")
    if name == "native_chat":
        text = text.replace("RP_CONTEXT = 262144", POLICY).replace("RP_MAX_OUTPUT_TOKENS = 4096\n", "")
    elif name == "native_runner":
        text = text.replace("from runner_profile import RP_CONTEXT, ", "from native_chat import RP_POLICY\nfrom runner_profile import ")
    elif name == "production_native_factory":
        text = text.replace("KV_4B, RP_CONTEXT, RP_ASSISTANT", "KV_4B, RP_ASSISTANT\nfrom native_chat import RP_POLICY, load_rp_policy")
        text = text.replace("CRITICAL_RAM_MIB, NativeResidencyRuntime, RP_RAM_PERCENT,", "NativeResidencyRuntime,")
        text = text.replace("            configure_rp()\n", """            load_rp_policy(private / 'rp-policy.json', total_ram_mib)
            configure_rp()
""")
    elif name == "residency_runtime":
        text = text.replace("import RP_CONTEXT, RP_MAX_OUTPUT_TOKENS, RP_REQUEST_POLICY", "import RP_POLICY, RP_REQUEST_POLICY")
        text = text.replace("RP_RAM_PERCENT = 10\n", "").replace("CRITICAL_RAM_MIB = 2048\n", "")
        text = text.replace("    def command(self, action, operator=None):", EDIT+"    def command(self, action, operator=None):")
        text = text.replace("below 10%", "below the configured reserve")
    else:
        text = text.replace("from native_chat import RP_CONTEXT", "from native_chat import RP_POLICY")
        text = text.replace(", RP_CONTEXT\n", ", RP_POLICY\n")
        text = text.replace("if self.context == RP_CONTEXT else '27B'", "if self.target == 'rp' else '27B'")
    if name in ("production_native_factory", "residency_runtime"):
        text = text.replace("10% free RAM", '{RP_POLICY["reserve"]}% free RAM')
        text = text.replace("CRITICAL_RAM_MIB", "RP_POLICY['critical']").replace("RP_RAM_PERCENT", "RP_POLICY['reserve']")
    return text.replace("RP_CONTEXT", "RP_POLICY['context']").replace("RP_MAX_OUTPUT_TOKENS", "RP_POLICY['output']")

MODULES = ["native_chat","native_endpoint","native_runner","production_native_factory","residency_requests","residency_runtime","runner_profile","production_host_memory"]
FILES = [ops.STATE/"production_host_memory.py" if n=="production_host_memory" else ops.CODE/(n+".py") for n in MODULES]
FILES += [ops.LAUNCH, ops.READY, ops.RUNNER, ops.PACKAGE]
FOLDER = ops.NATIVE/"rollback"/"homelab-rp-policy"


def project(original):
    output = {}
    for path in FILES:
        data = original[path]
        if path.name=="boot_gate_resilient.py":
            prior = b"7CC7DB2D868F3EBE9958DC42EEC84B880D6E4812B8497CB789E1CEA31431A8F1"
            data = data.replace(prior, prior+b"', '"+GUARD, 1)
            compile(data, str(path), "exec")
        elif path.suffix==".py":
            data = patch(path.stem, data.decode()).encode()
            compile(data, str(path), "exec")
        else:
            for source,new in output.items():
                data = data.replace(digest(original[source]).upper().encode(), digest(new).upper().encode())
        check(data!=original[path], path.name)
        output[path] = data
    return output

PINS = {
    "native_chat.py": ("600f35ca594edf7698c9c95764b5dbed37e57004071fc588968cf6ed46a13656",
        "5995b4b2dbe274ce7fda0a7df74a3146f884d7942499efc08de6b85fb01eb4a1"),
    "native_endpoint.py": ("004e7712dbf1f1601db4b29a1272bb174e47a309f64b39f22aebd6ae4b3eeb6f",
        "55fb040d8cfb54aa6488c6a9d786497476caf0874552a1598f38a3c4103a8063"),
    "native_runner.py": ("96d04d89e4930b3fed3e1ff4b3ca5ebfe7e0bd34dda51c9ab4bfc8bb72f1ec75",
        "874d49e01c7b2f54a1ca6a88caebfaae6b2f5dbc212fc5631c793b3a80ea1e21"),
    "production_native_factory.py": ("79095ead8ae0bd894d4549a0bbd5ab7f682d85927ebca67040ed96165065f17b",
        "a4045bb7fedb9322dad8c9d94a5a6bd1cc76762b46ef7b5361d0ff55e2f43c0c"),
    "residency_requests.py": ("79bf470885da2ba274aa5064ac5fcf43b82df19c73a68e51885f4b64111447b6",
        "a1fb5ec89169f64ae5b4fba788fa1083e8ba2acdab3082ea92caec60974b1175"),
    "residency_runtime.py": ("45df7b9b72f76e139ea63e95551b47489446b75c3c27dece64baff393fd61ae1",
        "2c4ffb49a81364ee800e61d681329d2e1c8da4d1f5c1b9ab0df49c85537972b4"),
    "runner_profile.py": ("2a308b225c5ca31f453dd0d61b6e98778af80e11c2d2be515f378863b2e18b03",
        "6d31884034785a00fbc8fbeb94f85e2cef75965a3b3b1aa70a9f2e3431334718"),
    "production_host_memory.py": ("215ce86bc52e10d1003085a71117e2c977752db7465a519cd72f08eb38671d79",
        "851ff1357f7528c54beeab86b0fca39d381205d807dcee71e0e27807a22486b5"),
    "Start-AWACController.ps1": ("c6ee3652ba8ec7b5d9477a1e80bc16a7582cc8a24ec514040e083ddcb654e61b",
        "5a6fad78fd610831f7ccf940ab43b2effb5aaac9c647d92d86f773d7c5c3fff0"),
    "Assert-WUDV16Readiness.ps1": ("42257b9a40b1df4cc08e684f98f142234ffc84565113fa1b60830068219a8250",
        "f53770c002dc5c88e41374439f21a8a5de521b411af59deabfa2292b3b4c8d8c"),
    "Invoke-WUDV19Automatic.ps1": ("2c560a55e27d69b62d61f0ae2139a1f1714106328e9028778a88a01b1a370e9a",
        "3b69dcb6c06b0b16cd26b39488c407ba8078150a032362db567c36cd37615e1a"),
    "PackageHashes.json": ("ce5e81e5265918e9e5a4dd4dd32c21c1467a4f3b5d575fb6fbcb1825e648fcbc",
        "9e7326c855af28b3898e593866159e5d5133a44d7b440f10b5b4b17ee5c545a4"),
}
GUARD = b"CACF00A1EC227C062A97D3ADBF1F737DE3ED22931DAB8C52BCCD2997C7FB2E46"
GUARD_PINS = {
    "boot_gate_resilient.py": ("f24f41762b9225bb1e968c739785289a03c1bde0edbfaea622834f337fa5a908",
        "1fb8a9ae6893065d3392ccb326903749110bcc2d74c6eff71405689ebcb2e8ca"),
    "Start-AWACController.ps1": ("5a6fad78fd610831f7ccf940ab43b2effb5aaac9c647d92d86f773d7c5c3fff0",
        "f0990fc7b8e53dcfb0dbc92e551fb59d845a2b4964a2d0ce4aa47c5aff3afc45"),
    "Assert-WUDV16Readiness.ps1": ("f53770c002dc5c88e41374439f21a8a5de521b411af59deabfa2292b3b4c8d8c",
        "b288edbe0e22e57715a417a295af1df1006f39e36036d4678ee6526a09e41c7e"),
    "Invoke-WUDV19Automatic.ps1": ("3b69dcb6c06b0b16cd26b39488c407ba8078150a032362db567c36cd37615e1a",
        "1cece9fa23da6124bdbad2cad1706061daf15feb0b4b401ed347a5a9238b7d76"),
    "PackageHashes.json": ("9e7326c855af28b3898e593866159e5d5133a44d7b440f10b5b4b17ee5c545a4",
        "16285ef6d53d49077451883b3705ded0d12fb266efcae8856ad7a2d89437a94f"),
}
BROKER = ops.BROKER.with_name("WindowsBroker-40F99FCF.ps1")
BROKER_HASH = "40f99fcf1353eb45f79ba953dbbb4b2f963110c03dfdbe22a6d54bba35a95ec6"


def verify(files, version):
    for path, data in files.items():
        check(digest(data)==PINS[path.name][version], path.name)


def telemetry():
    from win_pipe import client
    return client("AWAC-Telemetry",{"action":"telemetry"},timeout=8)["result"]["Native residency"]


def restore(profile):
    if profile=="rp" and telemetry()["profile"]=="normal":
        ops.pipe("residency-load-rp")
    ops.wait(lambda: telemetry().get("profile")==profile and telemetry().get("can_change"), 360)


def deploy(before, after, broker, profile, dest):
    global stage
    stage = 20
    FOLDER.mkdir(exist_ok=True)
    for p,data in before.items():
        ops.backup(FOLDER/(p.name+"."+str(1-dest)),data)
    ops.backup(BROKER,broker)
    touched = resumed = False
    try:
        stage = 21
        ops.idle("normal")
        ops.maintenance()
        stage = 22
        with ops.interlock():
            ops.idle("maintenance")
            check(all(p.read_bytes()==data for p,data in before.items()),"Files changed")
            touched = True
            stage = 23
            ops.stop_controller()
            stage = 24
            for p,data in after.items():
                ops.replace(p,before[p],data)
        stage = 25
        ops.start_controller()
        resumed = True
        stage = 26
        ops.normal()
        stage = 27
        if dest:
            policy = ops.pipe("rp-policy-read")
            check(policy["editable"] and policy["values"],"Policy unavailable")
        verify({p:p.read_bytes() for p in FILES},dest)
    except Exception:
        failure = stage
        stage = 41
        if touched:
            if resumed and ops.ready("normal"):
                ops.maintenance()
            elif resumed:
                ops.idle("maintenance")
            with ops.interlock():
                stage = 42
                ops.stop_controller()
                stage = 43
                for p,data in before.items():
                    current = p.read_bytes()
                    check(current in (data,after[p]),p.name)
                    ops.replace(p,current,data)
            stage = 44
            ops.start_controller()
        stage = 45
        if ops.ready("maintenance"):
            ops.normal()
        restore(profile)
        stage = failure
        raise
    stage = 28
    restore(profile)


def main():
    global stage, FILES, FOLDER, PINS
    parser = argparse.ArgumentParser()
    parser.add_argument("--approve")
    parser.add_argument("--rollback",action="store_true")
    parser.add_argument("--guard",action="store_true")
    args = parser.parse_args()
    if args.guard:
        FILES = [ops.STATE/"boot_gate_resilient.py", ops.LAUNCH, ops.READY, ops.RUNNER, ops.PACKAGE]
        FOLDER = ops.NATIVE/"rollback"/"homelab-network-guard"
        PINS = GUARD_PINS
        if not args.rollback:
            collector = Path("D:/Docker/Maintenance/Kuma-Collectors/Collect-KumaHealth.ps1")
            check(digest(collector.read_bytes()).upper().encode()==GUARD,"Unexpected collector")
    version = int(args.rollback)
    for p in FILES:
        ops.safe(p)
    before = {p:p.read_bytes() for p in FILES}
    verify(before,version)
    stage = 11
    after = ({p:(FOLDER/(p.name+".0")).read_bytes() for p in FILES} if version else project(before))
    verify(after,1-version)
    broker = Path(__file__).with_name("WindowsBroker.ps1").read_bytes()
    check(digest(broker)==BROKER_HASH,"Broker mismatch")
    proof = digest(Path(__file__).read_bytes()+b"".join(before.values())+b"".join(after.values()))
    if sys.stdout is not None:
        print("Plan:",proof)
    if not args.approve:
        return
    check(args.approve==proof,"Plan changed")
    stage = 12
    ops.load_verifier()
    check(ops.task(ops.CONTROLLER)=="Running" and ops.task(ops.WATCHDOG) in ("Running","Ready"),"Task status")
    stage = 13
    state = telemetry()
    profile = state["profile"]
    check(profile in ("normal","rp") and not state.get("draft") and state["can_change"],"Profile busy or unsupported")
    if not version and not args.guard:
        check(not (ops.NATIVE/"rp-policy.json").exists(),"Existing policy")
    ops.idle("normal")
    with ops.interlock():
        pass
    deploy(before,after,broker,profile,1-version)


if __name__=="__main__":
    stage = 10
    try:
        main()
    except Exception:
        if sys.stderr is not None:
            raise
        sys.exit(stage)
