#!/usr/bin/env python3

import json
import pathlib
import os
import sys
import re
import nibabel as nib

import utils

def _resolve(p):
    if isinstance(p, str):
        return os.path.realpath(os.path.expandvars(os.path.expanduser(p)))
    return p

with open('config.json') as f:
    config = json.load(f)

if not "_inputs" in config:
    print("no _inputs in config.json.. can't generate bids structure without it")
    sys.exit(1)

intended_paths = []

#map the path specified by keys for each input
multi_counts = {}  # to handle multiple inputs
for id, input in enumerate(config["_inputs"]):
    input["_key2path"] = {}
    for key in input["keys"]:
        val = config[key]
        if isinstance(val, list):
            input["_multi"] = True
            if key not in multi_counts:
                multi_counts[key] = 0
            chosen = val[multi_counts[key]]
            input["_key2path"][key] = _resolve(chosen)
            multi_counts[key] += 1
        else:
            input["_multi"] = False
            input["_key2path"][key] = _resolve(val)

#now construct bids structure!
for id, input in enumerate(config["_inputs"]):
    path="bids"

    #all non raw data is stored under derivatives
    modality=utils.getModality(input)
    print("--> Modality: %s" %modality)

    if modality == "derivatives":
        if input["datatype"] in utils.DERIVATIVES_DIRNAMES:
            dirname = utils.DERIVATIVES_DIRNAMES[input["datatype"]]
        else:
            print("unknown derivative datatype - using input id")
            dirname = input["id"]+"."+input["datatype"]
        path+="/derivatives/" + dirname
        if input["_multi"]:
            path+=".%d" %(id+1)

    subject = None
    if "subject" in input["meta"]:
        subject = utils.label(input["meta"]["subject"], "sub")
        if modality != "derivatives":
            path+="/sub-"+subject
        name="sub-"+subject

    session = None
    if "session" in input["meta"]:
        session = utils.label(input["meta"]["session"], "ses")
        if modality != "derivatives":
            path+="/ses-"+session
        name+="_ses-"+session

    if modality != "derivatives":
        path+="/"+modality

    short_name=name

    if "task" in input["meta"]:
        name+="_task-"+utils.clean(input["meta"]["task"])
    elif "TaskName" in input["meta"]:
        name+="_task-"+utils.clean(input["meta"]["TaskName"])
    else:
        if input["datatype"] == utils.FUNC_TASK:
            print("meta.task is not set.. defaulting to rest")
            name+="_task-rest"
        if modality == "meg" or modality == "eeg":
            print("meta.task is not set.. defaulting to id%d" %(id+1))
            name+="_task-id%d" %(id+1)

    #meta contains both acq and acquisition set to different value
    #I am not sure why, but let's make acquisition take precedence
    acq = None
    if "acquisition" in input["meta"]:
        acq = utils.clean(input["meta"]["acquisition"])
    elif "acq" in input["meta"]:
        acq = utils.clean(input["meta"]["acq"])
        name+="_acq-"+acq
        short_name+="_acq-"+acq

    #handle multiple input by adding acq
    num_inputs = 1
    for key in input["keys"]:
        if isinstance(config[key], list):
            num_inputs = len(config[key])
    print("--> Number of inputs for %s found: %s" %(modality, num_inputs))
    if input["_multi"] and "run" not in input["meta"] and num_inputs>1:
        if acq == None:
            acq="id%d" %(id+1)
        name+="_acq-"+acq
        short_name+="_acq-"+acq

    #space entity is present only in the eeg modality and only in the short_name,
    #i.e. only for electrodes and coordsystem
    if "space" in input["meta"] and modality == "eeg":
        space = utils.clean(input["meta"]["space"])
        #name+="_space-"+space
        short_name+="_space-"+space

    #pet: BIDS entity order is task, trc, rec, run
    if modality == "pet":
        if "tracer" in input["meta"]:
            name+="_trc-"+utils.clean(input["meta"]["tracer"])
        if "reconstruction" in input["meta"]:
            name+="_rec-"+utils.clean(input["meta"]["reconstruction"])
        elif "rec" in input["meta"]:
            name+="_rec-"+utils.clean(input["meta"]["rec"])

    run = None
    if "run" in input["meta"]:
        #TODO - run should be an integer and it should not be 0-padded according to Tal
        #but on brainlife, it could be set to any string.. so I can't just convert to int as it could
        #raise invalid literal ValueError exception
        try:
            _run = utils.clean(input["meta"]["run"])
            run = str(int(_run)) #zero-cropped
            if modality == 'meg' or modality == 'eeg':
                run = str(_run) #not zero-cropped
            name+="_run-"+run
        except ValueError:
            print("can't parse run.. ignoring", input["meta"]["run"])

    if "proc" in input["meta"]:
        proc = utils.clean(input["meta"]["proc"])
        name+="_proc-"+proc

    if "rec" in input["meta"] and modality != "pet": #pet handles rec above (before run)
        rec = utils.clean(input["meta"]["rec"])
        name+="_rec-"+rec

    if "echo" in input["meta"]:
        echo = utils.clean(input["meta"]["echo"])
        name+="_echo-"+echo

    #make path directories
    print("creating directory", path)
    pathlib.Path(path).mkdir(parents=True, exist_ok=True)

    #just grab the first item in keys to lookup dirname..
    first_key = input["keys"][0]
    input_dir = os.path.dirname(input["_key2path"][first_key])

    dest=path+"/"+name
    short_dest=path+"/"+short_name #does not contain task and run

    ##################################################
    ##
    ## now handle each datatype
    ##

    if input["datatype"] == utils.ANAT_T1W:
        src=os.path.join(input_dir, 't1.nii.gz')
        utils.link(src, dest+"_T1w.nii.gz")
        utils.outputSidecar(dest+"_T1w.json", input)

    elif input["datatype"] == utils.ANAT_T2W:
        src=os.path.join(input_dir, 't2.nii.gz')
        utils.link(src, dest+"_T2w.nii.gz")
        utils.outputSidecar(dest+"_T2w.json", input)

    elif input["datatype"] == utils.PET:
        src=os.path.join(input_dir, 'pet.nii.gz')
        utils.link(src, dest+"_pet.nii.gz")
        #pet.json is already a BIDS PET sidecar; copy as-is (do not replace with meta)
        utils.copyJSON(os.path.join(input_dir, 'pet.json'), dest+"_pet.json")
        #blood files are optional
        for ext in ['tsv', 'json']:
            src=os.path.join(input_dir, 'blood.'+ext)
            if os.path.exists(src):
                utils.link(src, dest+"_recording-manual_blood."+ext)

    elif input["datatype"] == utils.DWI:
        print("--> Modality: dwi")

        #an input may hold more than one DWI series, each in its own folder with dwi.nii.gz
        dwi_dirs = []
        for root, dirs, files in os.walk(input_dir):
            if any(fname.startswith("dwi") and fname.endswith(".nii.gz") for fname in files):
                dwi_dirs.append(root)
        dwi_dirs.sort()
        print(f"--> Number of inputs for dwi found: {len(dwi_dirs)}")

        for run_counter, dwi_dir in enumerate(dwi_dirs, start=1):
            #one series is named like any other input (sub, ses, acq, run from meta). With several,
            #each gets a label: its phase-encoding direction when the series' own folder (relative to
            #the input, never the whole path) has AP, PA, LR or RL as a word, otherwise run-<n>
            label = ""
            if len(dwi_dirs) > 1:
                words = re.split(r'[^A-Z0-9]+', os.path.relpath(dwi_dir, input_dir).upper())
                direction = next((d for d in ("AP", "PA", "LR", "RL") if d in words), None)
                label = "_acq-"+direction if direction else "_run-%d" % run_counter
            dest_base = dest+label

            #a second input mapped to the same BIDS name links nothing (the files already exist);
            #writing its sidecar would replace the first input's, PhaseEncodingDirection included
            nii_existed = os.path.lexists(dest_base+"_dwi.nii.gz")

            for src, suffix in [
                ("dwi.nii.gz", "_dwi.nii.gz"),
                ("dwi.bvals", "_dwi.bval"),
                ("dwi.bvecs", "_dwi.bvec"),
                ("dwi.json", "_dwi.json"),
                ("sbref.nii.gz", "_sbref.nii.gz"),
                ("sbref.json", "_sbref.json"),
            ]:
                src = os.path.join(dwi_dir, src)
                if os.path.exists(src):
                    utils.link(src, dest_base+suffix)
                else:
                    print(src, "not found")

            if nii_existed:
                print(dest_base+"_dwi.nii.gz already exists; keeping its sidecar")
            else:
                utils.outputSidecar(dest_base+"_dwi.json", input)

            dest_under_sub = "/".join(dest_base.split("/")[2:])
            intended_paths.append(dest_under_sub+"_dwi.nii.gz")

    elif input["datatype"] == utils.FUNC_TASK:
        src=os.path.join(input_dir, 'bold.nii.gz')
        utils.link(src, dest+"_bold.nii.gz")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'sbref.nii.gz')
        utils.link(src, dest+"_sbref.nii.gz")
        src=os.path.join(input_dir, 'sbref.json')
        utils.link(src, dest+"_sbref.json")
        src=os.path.join(input_dir, 'physio.tsv.gz')
        utils.link(src, dest+"_physio.tsv.gz")
        src=os.path.join(input_dir, 'physio.json')
        utils.link(src, dest+"_physio.json")

        utils.outputSidecar(dest+"_bold.json", input)

        dest_under_sub = "/".join(dest.split("/")[2:])
        intended_paths.append(dest_under_sub+"_bold.nii.gz")

    elif input["datatype"] == utils.FUNC_REGRESSORS:
        src=os.path.join(input_dir, 'regressors.tsv')

        #desc- is only for derivatives..
        #https://github.com/bids-standard/bids-validator/issues/984
        #can't use input id to make it unique.. it looks like
        #https://fmriprep.org/en/stable/outputs.html#confound-regressors-description
        #dest+="_desc-confounds%d"%(id+1) #is this bids-compliant?

        #it looks like BIDS requires that regressors having "confounds" for desc?
        dest+="_desc-confounds"

        utils.link(src, dest+"_regressors.tsv")
        utils.outputSidecar(dest+"_regressors.json", input)

    elif input["datatype"] == utils.FMAP:

        #https://bids-specification.readthedocs.io/en/stable/04-modality-specific-files/01-magnetic-resonance-imaging-data.html

        # [CASE 1] Phase difference image and at least one magnitude image
        # phasediff.nii.gz
        # phasediff.json (should have EchoTime1 / Echotime2, IntendedFor)
        # magnitude1.nii.gz
        # magnitude2.nii.gz (optional)

        # [CASE 2] Two phase images and two magnitude images
        # phase1.nii.gz
        # phase1.json (should have EchoTime / IntendedFor set)
        # phase2.nii.gz
        # phase2.json (should have EchoTime / IntendedFor set)
        # magnitude1.nii.gz
        # magnitude2.nii.gz

        # [CASE 3] A real fieldmap image
        # magnitude.nii.gz
        # fieldmap.nii.gz
        # fieldmap.json (Units(like "rad/s") and IntendedFor should be set)
        # magnitude.json (Units(like "rad/s") and IntendedFor should be set)

        # [CASE 4] Multiple phase encoded directions ("pepolar")
        # dir-<label>_epi.nii.gz
        # dir-<label>_epi.json (should have PhaseEncodingDirection / TotalReadoutTime / IntendedFor )

        fmap_dest=dest #used later to reset IntendedFor
        fmap_dir=input_dir #used later to reset IntendedFor

        for key in input["keys"]:
            if not key.endswith("_json"):
                nii_key = key
                src=os.path.join(input_dir, nii_key+".nii.gz")
                if key.endswith("epi1") or key.endswith("epi2"):
                    nii_img=os.path.join(input_dir, nii_key+".nii.gz")
                    if os.path.exists(nii_img):
                        direction = utils.determineDir(input, nii_img, nii_key=nii_key)
                        utils.link(src, dest+"_dir-"+direction+"_epi.nii.gz")
                else:
                    utils.link(src, dest+"_"+nii_key+".nii.gz")

    elif input["datatype"] == utils.MEG_CTF:
        src=os.path.join(input_dir, 'meg.ds')
        #utils.copy_folder(src, dest+"_meg.ds") #just copy the content for now
        #utils.link(src, dest+"_meg.ds") #just copy the content for now
        utils.copyfile_ctf(src, dest+"_meg.ds")
        src=os.path.join(input_dir, 'channels.tsv')
        utils.link(src, dest+"_channels.tsv")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'headshape.pos')
        utils.link(src, short_dest+"_headshape.pos")
        src=os.path.join(input_dir, 'coordsystem.json')
        utils.link(src, short_dest+"_coordsystem.json")

        utils.outputSidecar(dest+"_meg.json", input)

    elif input["datatype"] == utils.MEG_FIF:
        src=os.path.join(input_dir, 'meg.fif')
        utils.link(src, dest+"_meg.fif")
        src=os.path.join(input_dir, 'channels.tsv')
        utils.link(src, dest+"_channels.tsv")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'headshape.pos')
        utils.link(src, short_dest+"_headshape.pos")
        src=os.path.join(input_dir, 'coordsystem.json')
        utils.link(src, short_dest+"_coordsystem.json")
        src=os.path.join(input_dir, 'calibration_meg.dat')
        utils.link(src, short_dest+"_acq-calibration_meg.dat")
        src=os.path.join(input_dir, 'crosstalk_meg.fif')
        utils.link(src, short_dest+"_acq-crosstalk_meg.fif")
        src=os.path.join(input_dir, 'destination.fif')
        utils.link(src, short_dest+"_destination.fif")

        utils.outputSidecar(dest+"_meg.json", input)

    elif input["datatype"] == utils.EEG_EEGLAB:
        src=os.path.join(input_dir, 'eeg.fdt')
        utils.link(src, dest+"_eeg.fdt")
        src=os.path.join(input_dir, 'eeg.set')
        utils.link(src, dest+"_eeg.set")
        src=os.path.join(input_dir, 'channels.tsv')
        utils.link(src, dest+"_channels.tsv")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'electrodes.tsv')
        utils.link(src, short_dest+"_electrodes.tsv")
        src=os.path.join(input_dir, 'coordsystem.json')
        utils.link(src, short_dest+"_coordsystem.json")

        utils.outputSidecar(dest+"_eeg.json", input)

    elif input["datatype"] == utils.EEG_EDF:
        src=os.path.join(input_dir, 'eeg.edf')
        utils.link(src, dest+"_eeg.edf")
        src=os.path.join(input_dir, 'channels.tsv')
        utils.link(src, dest+"_channels.tsv")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'electrodes.tsv')
        utils.link(src, short_dest+"_electrodes.tsv")
        src=os.path.join(input_dir, 'coordsystem.json')
        utils.link(src, short_dest+"_coordsystem.json")

        utils.outputSidecar(dest+"_eeg.json", input)

    elif input["datatype"] == utils.EEG_BRAINVISION:
        src=os.path.join(input_dir, 'eeg.eeg')
        utils.link(src, dest+"_eeg.eeg")
        src=os.path.join(input_dir, 'eeg.vhdr')
        utils.link(src, dest+"_eeg.vhdr")
        src=os.path.join(input_dir, 'eeg.vmrk')
        utils.link(src, dest+"_eeg.vmrk")
        rc=os.path.join(input_dir, 'channels.tsv')
        utils.link(src, dest+"_channels.tsv")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'electrodes.tsv')
        utils.link(src, short_dest+"_electrodes.tsv")
        src=os.path.join(input_dir, 'coordsystem.json')
        utils.link(src, short_dest+"_coordsystem.json")

        utils.outputSidecar(dest+"_eeg.json", input)

    elif input["datatype"] == utils.EEG_BDF:
        src=os.path.join(input_dir, 'eeg.bdf')
        utils.link(src, dest+"_eeg.bdf")
        src=os.path.join(input_dir, 'channels.tsv')
        utils.link(src, dest+"_channels.tsv")
        src=os.path.join(input_dir, 'events.tsv')
        utils.link(src, dest+"_events.tsv")
        src=os.path.join(input_dir, 'events.json')
        utils.link(src, dest+"_events.json")
        src=os.path.join(input_dir, 'electrodes.tsv')
        utils.link(src, short_dest+"_electrodes.tsv")
        src=os.path.join(input_dir, 'coordsystem.json')
        utils.link(src, short_dest+"_coordsystem.json")

        utils.outputSidecar(dest+"_eeg.json", input)

    else:
        #others are considered derivatives and the entire files/dirs will be copied over
        if input["datatype"] == utils.FREESURFER and subject:
            #FreeSurfer subjects dir: fMRIPrep, sMRIPrep and PETPrep look for
            #<subjects_dir>/sub-<label> only, so no session/run/etc. in the name
            dest = path+"/sub-"+subject
        for key in input["keys"]:
            print("..", key)
            base = os.path.basename(config[key])
            src=config[key] #does not work with multi input!
            utils.link(src, dest)
        utils.outputSidecar(path+".json", input)

#fix IntendedFor field and PhaseEncodingDirection for fmap json files
for input in config["_inputs"]:
    if input["datatype"] == utils.FMAP:
        #set "correct" IntendedFor
        dest=fmap_dest #does not work with multi input!
        input_dir=fmap_dir #does not work with multi input!

        #every image with a _json key, plus images BIDS needs a sidecar for even without one
        nii_keys = [key[:-5] for key in input["keys"] if key.endswith("_json")] #remove suffix "_json"
        nii_keys += [key for key in input["keys"] if key in utils.FMAP_SIDECAR_KEYS and key not in nii_keys]
        for nii_key in nii_keys:
            src=os.path.join(input_dir, nii_key+".json")
            f_json = dest+"_"+nii_key+".json"
            nii_img=os.path.join(input_dir, nii_key+".nii.gz")
            if not os.path.exists(src) and not os.path.exists(nii_img):
                continue #this fieldmap image isn't in the dataset
            if nii_key.endswith("epi1") or nii_key.endswith("epi2"):
                if os.path.exists(nii_img):
                    direction = utils.determineDir(input, nii_img, nii_key=nii_key)
                    f_json = dest + "_dir-" + direction + "_epi.json"
            if os.path.exists(src):
                utils.copyJSON(src, f_json, override={"IntendedFor": intended_paths})
            else:
                #no .json in the dataset (EchoTime1/2 etc. are in its metadata): write it from meta
                sidecar = utils.fmapSidecar(input, nii_key)
                sidecar["IntendedFor"] = intended_paths
                print("no", src, "- writing", f_json, "from meta")
                with open(f_json, "w") as outfile:
                    json.dump(sidecar, outfile)
            #fix PhaseEncodingDirection (when it is known; phasediff/fieldmap don't need it)
            if os.path.exists(nii_img) and os.path.exists(f_json):
                with open(f_json) as f:
                    has_pe = "PhaseEncodingDirection" in json.load(f)
                if has_pe or "PhaseEncodingDirection" in input["meta"]:
                    print(nii_key)
                    updated_pe = utils.correctPE(input, nii_img, nii_key)
                    utils.copyJSON(f_json, f_json, override={"PhaseEncodingDirection": updated_pe})

#generate fake dataset_description.json
name="brainlife"
if "TASK_ID" in os.environ:
    name += " task:"+os.environ["TASK_ID"]
desc = {
  "Name": name,
  "BIDSVersion": "1.4.0",
  "Authors": [ "Brainlife <brainlife.io@gmail.com>" ]
}
pathlib.Path("bids").mkdir(parents=True, exist_ok=True)
with open("bids/dataset_description.json", 'w') as f:
    print("writing dataset_description.json", desc)
    json.dump(desc, f)
