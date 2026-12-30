#!/usr/bin/perl
# One PID and IPC namespace for a group of tabs. Only exists while the user has WPS open.
use strict;
use warnings;
use IO::Socket::UNIX;
use IO::Select;
use POSIX qw(WNOHANG);
use Fcntl qw(:flock :DEFAULT);
use Socket qw(SOCK_STREAM);
use Time::HiRes qw(time sleep);
die "private session only" unless $$==1 && $<==1000;
my $base='/opt/kingsoft/wps-office/office6';
my $sock='/run/user/1000/office.sock';
umask 0077;
open(my $lock,'>>','/run/user/1000/office.lock') or die;
flock($lock,LOCK_EX|LOCK_NB) or die 'already started';
# Only the first process of a cold start may supply the missing preference.
# This is the checkbox in the default-associations dialog. Preserve every
# existing choice, license state, unrelated byte and previously opened file.
sub quiet_association_check {
    my $dir='/home/m6/.config/Kingsoft';
    my $file="$dir/Office.conf";
    return if -l '/home/m6/.config' || -l $dir || -l $file || !-f $file;
    my @st=stat($file);
    return unless @st && $st[3]==1 && $st[4]==$< && $st[7]>0 && $st[7]<8*1024*1024;
    open my $input,'<:raw',$file or return;
    local $/;
    my $bytes=<$input>;
    close $input;
    return unless defined($bytes) && length($bytes)==$st[7];
    my $key='common\do_not_detect_file_association_while_startup';
    return if index($bytes,'do_not_detect_file_association_while_startup')>=0;
    return unless $bytes=~/^common\\AcceptedEULA=true\r?$/m;
    return unless $bytes=~s/^(\[6\.0\])(\r?\n)/$1$2$key=true$2/m;
    my $temp="$dir/.s800-prefs-$$";
    sysopen my $out,$temp,O_CREAT|O_EXCL|O_WRONLY,0600 or return;
    binmode $out;
    my $ok=print $out $bytes;
    my $closed=close $out;
    my @now=lstat($file);
    if ($ok && $closed && @now && $now[0]==$st[0] && $now[1]==$st[1] &&
        $now[7]==$st[7] && $now[9]==$st[9] && !-l $file && rename($temp,$file)) {return;}
    unlink $temp;
}
quiet_association_check();
unlink $sock if -S $sock;
my $server=IO::Socket::UNIX->new(Type=>SOCK_STREAM,Local=>$sock,Listen=>6) or die $!;
my $watch=IO::Select->new($server);
$SIG{TERM}=sub{exit 0};
$SIG{INT}=sub{exit 0};
$SIG{PIPE}='IGNORE';
my $recent=time;
sub launch {
    my ($kind,@path)=@_;
    return 'INVALID' unless defined $kind and $kind=~/\A(?:wps|et|wpp|wpspdf|wpsoffice)\z/ and @path<=32;
    for my $p (@path) {
        return 'INVALID' unless $p=~m!^/(?:home/m6/|run/user/1000/gvfs/|media/|run/media/|mnt/|tmp/)! && $p!~m!(?:\A|/)\.\.(?:/|\z)! && $p!~/[\0-\037]/;
        return 'MISSING' unless -f $p && -r $p;
    }
    my @args;
    my $app='wpsoffice';
    if (@path) {@args=@path;}
    elsif ($kind eq 'wpsoffice') {@args=('/prometheus');}
    elsif ($kind eq 'wpspdf') {$app='wpspdf';}
    else {
        my %ext=(wps=>'docx',et=>'xlsx',wpp=>'pptx');
        @args=('-t',"$base/mui/zh_CN/templates/newfile.$ext{$kind}");
    }
    my $pid=fork();
    return 'ERROR' unless defined $pid;
    if (!$pid) {
        close $server; close $lock;
        $SIG{TERM}=$SIG{INT}=$SIG{PIPE}='DEFAULT';
        exec { "$base/$app" } "$base/$app",@args or POSIX::_exit(127);
    }
    $recent=time;
    return 'OK';
}
sub primary {
    for my $file (glob('/proc/[0-9]*/cmdline')) {
        next unless open(my $f,'<',$file);
        local $/; my $args=<$f>//'';
        next unless $args=~m!^\Q$base\E/(?:wps|et|wpp|wpspdf|wpsoffice)\0!;
        next if $args=~m!\0(?:/opt/kingsoft/.*?\.so\0|--type=)!s;
        return 1;
    }
    return 0;
}
die "failed to start" unless launch(@ARGV) eq 'OK';
while (1) {
    while (waitpid(-1,WNOHANG)>0) {}
    if ($watch->can_read(1.0)) {
        if (my $client=$server->accept()) {
            eval {
                local $SIG{ALRM}=sub{die 'timeout'};alarm 2;
                my $packet='';
                while (length($packet)<131072 && sysread($client,my $chunk,8192)) { $packet.=$chunk; }
                alarm 0;
                if (length($packet)<131072 && substr($packet,-1) eq "\0") {
                    print $client launch(split(/\0/,$packet));
                }
            };
            alarm 0;
            close $client;
        }
    }
    if (time-$recent>4) {
        if (primary()) {$recent=time;}
        else {last;}
    }
}
unlink $sock;
# Only helpers in this private PID namespace remain. No user session processes are targeted.
for my $item (glob('/proc/[0-9]*/cmdline')) {
    my ($pid)=$item=~m!^/proc/([0-9]+)/!;
    next if $pid<2 || !open(my $f,'<',$item);
    local $/;my $cmd=<$f>//'';
    kill 'TERM',$pid if index($cmd,$base.'/')==0;
}
sleep .45;
