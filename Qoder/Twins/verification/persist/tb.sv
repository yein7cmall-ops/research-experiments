`timescale 1ns/1ps
module tb;
 reg clk=0,reset_n=0,rx=1;always #10 clk=~clk;
 tri1 scl,sda;reg line=0;assign sda=line?1'b0:1'bz;wire tx;
 localparam C=16;
 twin_b #(.CPB(C),.QUARTER(5),.WAIT_CYCLES(90)) dut(clk,reset_n,rx,tx,scl,sda);
 reg [7:0] mem[0:8191];integer i,writes=0;integer pointer=0;reg [7:0] shift;integer bitnum=0,octet=0;reg reading=0,running=0,skip=0,protect=0;
 always @(negedge sda) if(scl===1)begin running=1;bitnum=0;octet=0;reading=0;skip=0;end
 always @(posedge sda)if(scl===1)running=0;
 always @(posedge scl)if(running&&!skip)begin
  if(bitnum<8)begin shift={shift[6:0],sda};bitnum=bitnum+1;end
  else begin
   if(reading)begin if(sda)skip=1;pointer=pointer+1;end
   else case(octet)
    0:begin if(shift!==8'ha0&&shift!==8'ha1)$fatal(1,"bad chip");reading=shift[0];end
    1:pointer=shift*256;
    2:begin pointer=pointer+shift;if(pointer<7872||pointer>=8192||pointer%32!=0)$fatal(1,"bad address %d",pointer);end
    default:begin if(pointer<7872||pointer>8191||octet>=35)$fatal(1,"write outside");if(!protect)mem[pointer]=shift;writes=writes+1;pointer=pointer+1;end
   endcase
   bitnum=0;octet=octet+1;
  end
 end
 always @(negedge scl)begin
  if(!running||skip)line=0;
  else if(bitnum==8)line=!reading;
  else if(reading)line=!mem[pointer][7-bitnum];else line=0;
 end
 task send(input [7:0] v);integer j;begin rx=0;repeat(C)@(negedge clk);for(j=0;j<8;j=j+1)begin rx=v[j];repeat(C)@(negedge clk);end rx=1;repeat(C)@(negedge clk);end endtask
 task cmd(input [7:0] op,input [15:0] f); reg [7:0] ck;begin ck=8'hd7^8'h3c^op^f[7:0]^f[15:8];send('hd7);send('h3c);send(op);send(0);send(f[7:0]);send(f[15:8]);send(ck);wait(dut.busy);wait(!dut.busy);repeat(32)@(negedge clk);end endtask
 task boot;begin reset_n=0;repeat(50)@(negedge clk);reset_n=1;repeat(300)@(negedge clk);wait(dut.ready);repeat(4)@(negedge clk);end endtask
 initial begin #100000000;$fatal(1,"timeout");end
 initial begin
  for(i=0;i<8192;i=i+1)mem[i]='hff;
  boot();if(dut.blank!==3||dut.has||writes!=0||dut.failed)$fatal(1,"empty");
  mem[8117]=9;boot();cmd(8,3);cmd(9,16'hb29a);if(!dut.locked||writes!=0||mem[8117]!=9)$fatal(1,"nonempty");mem[8117]='hff;boot();
  cmd(8,3);cmd(9,16'hb29a);if(dut.gen!==1||writes!=192)$fatal(1,"seed g=%d writes=%d",dut.gen,writes);
  boot();if(dut.gen!==1||dut.synapses[7:4]!==1)$fatal(1,"restore");
  cmd(2,3);boot();if(dut.gen!==2||dut.synapses[7:4]!==2)$fatal(1,"learn");
  cmd(1,3);cmd(2,1);if(writes!=384)$fatal(1,"unchanged");
  mem[7872+32]^=8'h10;boot();if(dut.gen!==2||dut.good!==2)$fatal(1,"old CRC");
  cmd(3,3);boot();if(dut.gen!==3||dut.good!==3||dut.synapses[7:4]!==1)$fatal(1,"weaken");
  mem[7872+56]^=8'h02;boot();if(dut.gen!==2||dut.synapses[7:4]!==2)$fatal(1,"fallback CRC");
  protect=1;cmd(2,3);if(!dut.failed)$fatal(1,"readback");protect=0;boot();
  fork begin cmd(2,3);end begin wait(dut.nv.wi==3&&dut.nv.writing&&dut.nv.st==8);repeat(300)@(negedge clk);end join_any disable fork;
  boot();if(dut.gen!==2||dut.synapses[7:4]!==2)$fatal(1,"torn write");
  $display("PASS: blank, foreign region lock, seed, independent boot, strengthen, weaken, no-op, CRC, failed write, interrupted write");$finish;
 end
endmodule
