-- Loaded only for the last video. mpv 0.37 immediately pauses again if
-- unpaused at EOF with keep-open-pause=yes. Own that transition here.
local mp = require('mp')
local at_end = false

mp.observe_property('eof-reached', 'bool', function(_, eof)
    at_end = eof == true
    if at_end then mp.set_property_bool('pause', true) end
end)

-- Both the OSC play button and the keyboard toggle the same property.
-- A seek away from the end cancels replay, so play resumes at the new spot.
mp.observe_property('pause', 'bool', function(_, paused)
    if at_end and paused == false and mp.get_property_bool('eof-reached')
        and not mp.get_property_bool('seeking') then
        at_end = false
        mp.commandv('seek', 0, 'absolute+exact')
    end
end)
